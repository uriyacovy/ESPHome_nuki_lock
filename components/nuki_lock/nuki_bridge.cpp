#include "nuki_bridge.h"

#ifdef USE_NUKI_LOCK_BRIDGE

#include "nuki_lock.h"
#include "esphome/core/log.h"
#include "esphome/core/helpers.h"
#include "esphome/core/alloc_helpers.h"
#include "esphome/components/network/util.h"

#include <esp_crt_bundle.h>
#include <esp_random.h>
#include <sys/time.h>
#include <cstring>
#include <cinttypes>
#include <cstdio>
#include <algorithm>

namespace esphome::nuki_lock {

static const char *const TAG = "nuki_bridge";

// Requests the cloud may queue up while the lock is busy; more than that is answered with an error
static const size_t RELAY_QUEUE_MAX = 8;

// ═══════════════════════════════════════════════════════════════
//  Constructor & Lifecycle
// ═══════════════════════════════════════════════════════════════

NukiBridge::NukiBridge(NukiLockComponent *parent, const std::string &preference_prefix)
    : parent_(parent), preference_prefix_(preference_prefix) {}

void NukiBridge::setup() {
  bool from_yaml = !this->ws_token_.empty();
  this->load_credentials();

  if (from_yaml) {
    ESP_LOGI(TAG, "Using credentials from YAML configuration");
  } else if (this->has_credentials()) {
    ESP_LOGI(TAG, "Cloud credentials present (host_index=%u, bridge_id=%" PRIu32 ")",
             this->host_index_, this->bridge_id_);
  } else {
    ESP_LOGI(TAG, "No credentials, registering as a new bridge");
    this->generate_autonomous_token();
  }
  this->set_cloud_state(BridgeCloudState::Disconnected);
}

void NukiBridge::loop() {
  // Handle WebSocket events queued by the websocket task.
  while (true) {
    WsEvent ev;
    {
      std::lock_guard<std::mutex> lock(this->ws_events_mutex_);
      if (this->ws_events_.empty())
        break;
      ev = std::move(this->ws_events_.front());
      this->ws_events_.pop_front();
    }
    this->handle_ws_event(ev);
  }

  // (Re)connect, also after an error. Every attempt doubles the wait before the next one;
  // a session that got ready resets it.
  bool down = this->cloud_state_ == BridgeCloudState::Disconnected || this->cloud_state_ == BridgeCloudState::Error;
  if (down && this->has_credentials() && network::is_connected()) {
    uint32_t now = millis();
    if (!this->connect_attempted_ || now - this->last_reconnect_ms_ >= this->reconnect_interval_ms_) {
      this->connect_attempted_ = true;
      this->last_reconnect_ms_ = now;
      this->reconnect_interval_ms_ = std::min(this->reconnect_interval_ms_ * 2, RECONNECT_INTERVAL_MAX_MS);
      this->cloud_connect();
    }
  }

  this->relay_prune_queue();
  this->relay_process_queue();
}

void NukiBridge::dump_config() {
  ESP_LOGCONFIG(TAG, "Nuki Bridge Emulator:");
  ESP_LOGCONFIG(TAG, "  Host: sse%u-bridge.nuki.io", this->host_index_);
  ESP_LOGCONFIG(TAG, "  Bridge ID: %" PRIu32, this->bridge_id_);
  ESP_LOGCONFIG(TAG, "  Token: %s", this->ws_token_.empty() ? "(none)" : "(set)");
  ESP_LOGCONFIG(TAG, "  Cloud state: %s", cloud_state_name(this->cloud_state_));
  char uuid[37];
  if (this->parent_->is_paired() && !this->parent_->get_nuki_lock()->get_lock_uuid(uuid, sizeof(uuid))) {
    ESP_LOGW(TAG, "  The lock was paired without the bridge: unpair it and pair it again");
  }
}

// ═══════════════════════════════════════════════════════════════
//  Cloud WebSocket
// ═══════════════════════════════════════════════════════════════

void NukiBridge::cloud_connect() {
  if (this->ws_client_) {
    esp_websocket_client_destroy(this->ws_client_);
    this->ws_client_ = nullptr;
  }

  // Matches the Bridge v2 Wi-Fi firmware: "?t=<token>" until a bridgeId is assigned,
  // then "?c=<bridgeId>&t=<token>".
  char uri[160];
  if (this->bridge_id_ != 0) {
    snprintf(uri, sizeof(uri), "wss://sse%u-bridge.nuki.io/s/bridge?c=%" PRIu32 "&t=%s",
             this->host_index_, this->bridge_id_, this->ws_token_.c_str());
  } else {
    snprintf(uri, sizeof(uri), "wss://sse%u-bridge.nuki.io/s/bridge?t=%s",
             this->host_index_, this->ws_token_.c_str());
  }

  esp_websocket_client_config_t cfg = {};
  cfg.uri = uri;
  cfg.task_stack = 6144;
  cfg.buffer_size = 2048;
  cfg.cert_pem = nullptr;
  cfg.crt_bundle_attach = esp_crt_bundle_attach;
  cfg.reconnect_timeout_ms = 5000;
  cfg.disable_auto_reconnect = true;
  cfg.network_timeout_ms = 10000;
  cfg.ping_interval_sec = 10;
  cfg.pingpong_timeout_sec = 20;

  this->ws_client_ = esp_websocket_client_init(&cfg);
  if (!this->ws_client_) {
    this->cloud_error("Failed to init WebSocket client");
    return;
  }

  esp_websocket_register_events(this->ws_client_, WEBSOCKET_EVENT_ANY, ws_event_handler, this);
  this->set_cloud_state(BridgeCloudState::Connecting);

  if (esp_websocket_client_start(this->ws_client_) != ESP_OK) {
    esp_websocket_client_destroy(this->ws_client_);
    this->ws_client_ = nullptr;
    this->cloud_error("Failed to start WebSocket client");
  }
}

void NukiBridge::cloud_disconnect() {
  if (this->ws_client_) {
    esp_websocket_client_close(this->ws_client_, pdMS_TO_TICKS(1000));
    esp_websocket_client_destroy(this->ws_client_);
    this->ws_client_ = nullptr;
  }
  {
    // Nothing of the old connection may be handled after this
    std::lock_guard<std::mutex> lock(this->ws_events_mutex_);
    this->ws_events_.clear();
  }
  this->relay_queue_.clear();
  this->lock_announced_ = false;
  this->set_cloud_state(BridgeCloudState::Disconnected);
}

void NukiBridge::cloud_send(const json::json_build_t &build) {
  if (!this->ws_client_ || !esp_websocket_client_is_connected(this->ws_client_)) {
    ESP_LOGD(TAG, "Cannot send, WebSocket not connected");
    return;
  }
  auto message = json::build_json(build);
  ESP_LOGD(TAG, ">>> %s", message.c_str());
  esp_websocket_client_send_text(this->ws_client_, message.c_str(), message.size(), pdMS_TO_TICKS(1000));
}

// The connection is of no use anymore. loop() opens a new one after the reconnect interval.
void NukiBridge::cloud_error(const char *reason) {
  ESP_LOGE(TAG, "%s, next attempt in %" PRIu32 "s", reason, this->reconnect_interval_ms_ / 1000);
  this->lock_announced_ = false;
  this->set_cloud_state(BridgeCloudState::Error);
  this->fire_event("error");
}

void NukiBridge::ws_event_handler(void *arg, esp_event_base_t base, int32_t event_id, void *event_data) {
  // Runs on the websocket task: no logging or entity updates here (see WsEvent).
  auto *self = static_cast<NukiBridge *>(arg);
  auto *data = static_cast<esp_websocket_event_data_t *>(event_data);

  WsEvent ev;
  ev.id = event_id;
  switch (event_id) {
    case WEBSOCKET_EVENT_CONNECTED:
    case WEBSOCKET_EVENT_DISCONNECTED:
      break;
    case WEBSOCKET_EVENT_DATA:
      if (data->op_code == 9 || data->op_code == 10)
        return;
      if (data->op_code == 1 || data->op_code == 2 || data->op_code == 0) {
        // Text/binary frame, possibly delivered in pieces.
        if (data->payload_offset == 0)
          self->ws_rx_buffer_.clear();
        if (data->data_len > 0)
          self->ws_rx_buffer_.append(data->data_ptr, data->data_len);
        if (data->payload_offset + data->data_len < data->payload_len)
          return;
        ev.op_code = data->op_code == 0 ? 1 : data->op_code;
        ev.data.swap(self->ws_rx_buffer_);
      } else {
        ev.op_code = data->op_code;
        if (data->data_len > 0)
          ev.data.assign(data->data_ptr, data->data_len);
      }
      break;
    case WEBSOCKET_EVENT_ERROR:
      ev.error_type = (int) data->error_handle.error_type;
      ev.handshake_status = data->error_handle.esp_ws_handshake_status_code;
      ev.tls_err = (unsigned) data->error_handle.esp_tls_last_esp_err;
      ev.sock_errno = data->error_handle.esp_transport_sock_errno;
      break;
    default:
      return;
  }
  std::lock_guard<std::mutex> lock(self->ws_events_mutex_);
  self->ws_events_.push_back(std::move(ev));
}

void NukiBridge::handle_ws_event(const WsEvent &ev) {
  switch (ev.id) {
    case WEBSOCKET_EVENT_CONNECTED:
      this->on_ws_connected();
      break;
    case WEBSOCKET_EVENT_DISCONNECTED:
      this->on_ws_disconnected();
      break;
    case WEBSOCKET_EVENT_DATA:
      if (ev.op_code == 1 && !ev.data.empty()) {
        this->on_ws_data(ev.data);
      } else if (ev.op_code == 2 && !ev.data.empty()) {
        ESP_LOGW(TAG, "Binary frame (%u bytes): %s", (unsigned) ev.data.size(),
                 format_hex_pretty((const uint8_t *) ev.data.data(), std::min<size_t>(ev.data.size(), 64)).c_str());
        this->on_ws_data(ev.data);
      } else if (ev.op_code == 8) {
        int code = ev.data.size() >= 2 ? (((uint8_t) ev.data[0]) << 8) | (uint8_t) ev.data[1] : -1;
        std::string reason = ev.data.size() > 2 ? ev.data.substr(2) : "";
        ESP_LOGW(TAG, "Server closed the socket: code=%d reason='%s'", code, reason.c_str());
      } else {
        ESP_LOGD(TAG, "WS frame op=%d len=%u", ev.op_code, (unsigned) ev.data.size());
      }
      break;
    case WEBSOCKET_EVENT_ERROR:
      ESP_LOGW(TAG, "WS error: type=%d handshake_status=%d tls=0x%x sock_errno=%d", ev.error_type,
               ev.handshake_status, ev.tls_err, ev.sock_errno);
      this->cloud_error("Cloud WebSocket error");
      break;
    default:
      break;
  }
}

void NukiBridge::on_ws_connected() {
  ESP_LOGI(TAG, "Cloud WebSocket connected");
  this->set_cloud_state(BridgeCloudState::Connected);
  this->fire_event("connected");
  // The server mints a fresh bridgeId for every BridgeIdRequest, so only ask when we
  // have none; an existing id (from YAML or NVS) must be kept, not replaced.
  if (this->bridge_id_ == 0) {
    this->send_bridge_id_request();
  } else {
    this->set_cloud_state(BridgeCloudState::Identified);
    this->send_push_nukis_request();
    this->send_get_time_request();
  }
}

void NukiBridge::on_ws_disconnected() {
  ESP_LOGW(TAG, "Cloud WebSocket disconnected");
  // The answers to these could not be sent anymore
  this->relay_queue_.clear();
  this->lock_announced_ = false;
  this->set_cloud_state(BridgeCloudState::Disconnected);
  this->fire_event("disconnected");
}

void NukiBridge::on_ws_data(const std::string &data) {
  ESP_LOGD(TAG, "<<< %s", data.c_str());

  bool parsed = json::parse_json(data, [this](JsonObject msg) -> bool {
    const char *name = msg["name"] | "";
    if (strcmp(name, "BridgeIdResponse") == 0) {
      this->handle_bridge_id_response(msg);
    } else if (strcmp(name, "PushNukisResponse") == 0) {
      this->handle_push_nukis_response(msg);
    } else if (strcmp(name, "KeyturnerRequest") == 0) {
      this->handle_keyturner_request(msg);
    } else if (strcmp(name, "GetTimeRequest") == 0) {
      this->handle_get_time_request(msg);
    } else if (strcmp(name, "KeyturnerEventResponse") == 0 || strcmp(name, "GetTimeResponse") == 0) {
      ESP_LOGD(TAG, "%s received", name);
    } else if (name[0] == '\0') {
      ESP_LOGW(TAG, "Cloud message missing 'name'");
    } else {
      ESP_LOGD(TAG, "Unhandled cloud message: %s", name);
    }
    return true;
  });
  if (!parsed) {
    ESP_LOGW(TAG, "Cloud message is not a JSON object");
  }
}

void NukiBridge::send_bridge_id_request() {
  this->cloud_send([](JsonObject root) { root["name"] = "BridgeIdRequest"; });
}

uint32_t NukiBridge::lock_nuki_id() const {
  uint32_t id = this->parent_->get_lock_nuki_id();
  return id != 0 ? id : this->nuki_id_;
}

uint32_t NukiBridge::lock_device_type() const {
  uint8_t type = this->parent_->get_nuki_lock_config()->deviceType;
  return type != 255 ? type : this->device_type_;
}

void NukiBridge::announce_lock() {
  if (this->cloud_state_ == BridgeCloudState::Identified || this->cloud_state_ == BridgeCloudState::Ready) {
    this->send_push_nukis_request();
  }
}

void NukiBridge::send_push_nukis_request() {
  // The cloud needs the lock's UUID, which the lock only sends while pairing. A pairing
  // from before the bridge was added doesn't have it (and used another id and name than
  // the cloud expects of this bridge), so that lock isn't announced.
  uint32_t lock_id = this->lock_nuki_id();
  char uuid[37];
  bool paired = this->parent_->is_paired();
  bool has_uuid = this->parent_->get_nuki_lock()->get_lock_uuid(uuid, sizeof(uuid));
  bool announce = paired && has_uuid && lock_id != 0;
  if (paired && !has_uuid && !this->repair_warning_logged_) {
    this->repair_warning_logged_ = true;
    ESP_LOGW(TAG, "The lock was paired without the bridge, the Nuki cloud can't use it: unpair it and pair it again");
  }

  // Same shape as a real Bridge v2: {"deviceType","nukiId","uuid","rssi"} per lock,
  // then the bridge's LAN address (0.0.0.0 until it has one).
  char ip[network::IP_ADDRESS_BUFFER_SIZE] = "0.0.0.0";
  for (auto &addr : network::get_ip_addresses()) {
    if (addr.is_ip4() && addr.is_set()) {
      addr.str_to(ip);
      break;
    }
  }

  this->cloud_send([&](JsonObject root) {
    root["name"] = "PushNukisRequest";
    JsonArray nukis = root["nukis"].to<JsonArray>();
    if (announce) {
      JsonObject nuki = nukis.add<JsonObject>();
      nuki["deviceType"] = this->lock_device_type();
      nuki["nukiId"] = lock_id;
      nuki["uuid"] = uuid;
      nuki["rssi"] = this->parent_->get_nuki_lock()->get_rssi();
    }
    root["ip"] = ip;
    root["port"] = 8080;
  });
  this->lock_announced_ = announce;
}

void NukiBridge::send_get_time_request() {
  this->cloud_send([](JsonObject root) { root["name"] = "GetTimeRequest"; });
}

void NukiBridge::handle_bridge_id_response(JsonObject msg) {
  int err = msg["errorCode"] | -1;
  if (err != 0) {
    ESP_LOGE(TAG, "BridgeIdResponse errorCode=%d", err);
    this->cloud_error("The cloud did not assign a bridge id");
    return;
  }
  uint32_t bid = msg["bridgeId"] | (uint32_t) 0;
  if (bid != 0 && this->bridge_id_ != 0 && bid != this->bridge_id_) {
    ESP_LOGW(TAG, "Ignoring new bridgeId from cloud; keeping the configured one");
  } else if (bid != 0 && this->bridge_id_ == 0) {
    this->bridge_id_ = bid;
    this->save_credentials();
    ESP_LOGI(TAG, "Bridge ID confirmed & saved to NVS: %" PRIu32, this->bridge_id_);
    if (this->parent_->is_paired()) {
      // The lock knows us under another id than the one the cloud just assigned
      ESP_LOGW(TAG, "The lock was paired before the bridge was registered: unpair it and pair it again");
    }
  }
  if (this->bridge_id_ == 0) {
    this->cloud_error("BridgeIdResponse without a bridge id");
    return;
  }
  this->set_cloud_state(BridgeCloudState::Identified);
  this->fire_event("bridge_id_received");
  this->send_push_nukis_request();
  this->send_get_time_request();
}

void NukiBridge::handle_push_nukis_response(JsonObject msg) {
  int err = msg["errorCode"] | -1;
  if (err != 0) {
    ESP_LOGE(TAG, "PushNukisResponse errorCode=%d", err);
    this->cloud_error("The cloud did not accept the lock list");
    return;
  }
  if (this->cloud_state_ != BridgeCloudState::Ready) {
    ESP_LOGI(TAG, "Nuki Bridge cloud session ready");
  }
  this->reconnect_interval_ms_ = RECONNECT_INTERVAL_MIN_MS;
  this->set_cloud_state(BridgeCloudState::Ready);
  // Tell the cloud the lock is reachable; otherwise it stays offline after an outage
  // until the lock's state happens to change.
  this->send_keyturner_event();
}

void NukiBridge::handle_keyturner_request(JsonObject msg) {
  ESP_LOGI(TAG, "KeyturnerRequest received from cloud");
  this->fire_event("keyturner_request");

  BridgeRelayTarget target;
  target.app_id = msg["appId"] | (uint32_t) 0;
  target.nuki_id = msg["nukiId"] | (uint32_t) 0;
  target.device_type = msg["deviceType"] | (uint32_t) 4;
  const char *payload = msg["payload"] | "";
  const char *characteristic = msg["characteristic"] | "usdio";

  if (payload[0] == '\0') {
    this->relay_send_error(target, "empty payload");
    return;
  }
  if (strcmp(characteristic, "usdio") != 0) {
    // Everything is written to the lock's USDIO characteristic, where only encrypted
    // commands belong
    ESP_LOGW(TAG, "KeyturnerRequest for characteristic '%s'", characteristic);
    this->relay_send_error(target, "unsupported characteristic");
    return;
  }
  if (this->relay_queue_.size() >= RELAY_QUEUE_MAX) {
    this->relay_send_error(target, "queue full");
    return;
  }

  BridgeRelayRequest req;
  req.payload = payload;
  req.target = target;
  req.ttl = msg["ttl"] | (uint32_t) 0;
  req.received_ms = millis();
  this->relay_queue_.push_back(std::move(req));

  ESP_LOGD(TAG, "Queued relay request (queue=%u)", (unsigned) this->relay_queue_.size());
}

void NukiBridge::handle_get_time_request(JsonObject msg) {
  struct timeval tv;
  gettimeofday(&tv, nullptr);
  this->cloud_send([&](JsonObject root) {
    root["name"] = "GetTimeResponse";
    root["time"] = (uint32_t) tv.tv_sec;
    root["correlationId"] = msg["correlationId"];
  });
}

void NukiBridge::send_keyturner_event() {
  if (this->cloud_state_ != BridgeCloudState::Ready || !this->lock_announced_) {
    this->keyturner_event_owed_ = true;
    return;
  }
  uint32_t lock_id = this->lock_nuki_id();
  // The lock signals one change several times in a row; the cloud only needs to hear once.
  uint32_t now = millis();
  if (this->last_keyturner_event_ms_ != 0 && now - this->last_keyturner_event_ms_ < 1000) return;
  this->last_keyturner_event_ms_ = now | 1;
  this->keyturner_event_owed_ = false;

  this->cloud_send([&](JsonObject root) {
    root["name"] = "KeyturnerEventRequest";
    root["nukiId"] = lock_id;
    root["deviceType"] = this->lock_device_type();
  });
  this->fire_event("keyturner_event");
  ESP_LOGI(TAG, "Sent KeyturnerEventRequest for lock %" PRIu32, lock_id);
}

void NukiBridge::on_lock_reachable() {
  if (this->keyturner_event_owed_) this->send_keyturner_event();
}

// ═══════════════════════════════════════════════════════════════
//  Relay Processing
// ═══════════════════════════════════════════════════════════════

void NukiBridge::relay_prune_queue() {
  while (!this->relay_queue_.empty()) {
    auto &front = this->relay_queue_.front();
    if (front.ttl > 0 && (millis() - front.received_ms) / 1000 >= front.ttl) {
      ESP_LOGW(TAG, "Relay request expired (ttl=%" PRIu32 "s)", front.ttl);
      this->relay_queue_.pop_front();
    } else {
      break;
    }
  }
}

void NukiBridge::relay_process_queue() {
  // One request at a time: NukiBle reports its answer or, after its timeout, that there was none
  if (this->relay_waiting_ || this->relay_queue_.empty()) return;

  const BridgeRelayTarget target = this->relay_queue_.front().target;
  if (this->parent_->relay_active()) {
    // The last request got its answer, but the lock may still send more for it (one
    // command produces several: accepted, states, complete). An app sends its next request
    // only when it has what it waited for, so the same app may go on right away. A request
    // of another app waits until the lock is quiet, or it would get those answers.
    if (!(target == this->relay_target_)) return;
  } else if (!this->parent_->can_relay()) {
    return;  // one of our own commands is running
  }

  uint8_t payload[512];
  size_t len = base64_decode(this->relay_queue_.front().payload, payload, sizeof(payload));
  this->relay_queue_.pop_front();
  if (len == 0) {
    this->relay_send_error(target, "invalid payload");
    return;
  }

  this->relay_waiting_ = true;
  this->relay_target_ = target;

  bool ok = this->parent_->execute_relay_command(
      payload, len,
      [this, target](bool success, const uint8_t *res, size_t res_len) {
        if (res != nullptr && res_len > 0) {
          // Each lock indication goes back as its own KeyturnerResponse.
          this->relay_waiting_ = false;
          this->relay_send_response(target, res, res_len);
          this->fire_event("keyturner_response");
        } else if (!success) {
          this->relay_waiting_ = false;
          this->relay_send_error(target, "no answer from the lock");
        }
      });

  if (!ok) {
    this->relay_waiting_ = false;
    this->relay_send_error(target, "could not send to the lock");
  }
}

// Response formats are copied from the Bridge v2 Wi-Fi firmware, which echoes appId and
// sends no correlationId.
void NukiBridge::relay_send_response(const BridgeRelayTarget &target, const uint8_t *data, size_t len) {
  std::string payload = base64_encode(data, len);
  this->cloud_send([&](JsonObject root) {
    root["name"] = "KeyturnerResponse";
    root["deviceType"] = target.device_type;
    root["nukiId"] = target.nuki_id;
    root["appId"] = target.app_id;
    root["payload"] = payload;
    root["characteristic"] = "usdio";
  });
}

void NukiBridge::relay_send_error(const BridgeRelayTarget &target, const char *reason) {
  // The firmware only has a numeric errorCode; the meaning of its values is unknown, so
  // every failure is reported as 1 and the reason only logged.
  ESP_LOGW(TAG, "Relay failed: %s", reason);
  this->keyturner_event_owed_ = true;
  this->cloud_send([&](JsonObject root) {
    root["name"] = "KeyturnerResponse";
    root["deviceType"] = target.device_type;
    root["nukiId"] = target.nuki_id;
    root["appId"] = target.app_id;
    root["errorCode"] = "1";
  });
}

// ═══════════════════════════════════════════════════════════════
//  Registration & Persistence
// ═══════════════════════════════════════════════════════════════

void NukiBridge::generate_autonomous_token() {
  uint8_t rand_bytes[16];
  esp_fill_random(rand_bytes, 16);
  rand_bytes[6] = (rand_bytes[6] & 0x0F) | 0x40;  // UUID v4
  rand_bytes[8] = (rand_bytes[8] & 0x3F) | 0x80;  // variant 1
  char uuid_str[37];
  snprintf(uuid_str, sizeof(uuid_str),
           "%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x",
           rand_bytes[0], rand_bytes[1], rand_bytes[2], rand_bytes[3],
           rand_bytes[4], rand_bytes[5], rand_bytes[6], rand_bytes[7],
           rand_bytes[8], rand_bytes[9], rand_bytes[10], rand_bytes[11],
           rand_bytes[12], rand_bytes[13], rand_bytes[14], rand_bytes[15]);
  this->ws_token_ = uuid_str;
  this->bridge_id_ = 0;
  // sse1..sse9-bridge.nuki.io all resolve; spread new bridges across them.
  this->host_index_ = 1 + esp_random() % 9;
  this->save_credentials();
  // The token is the bridge's credential for the cloud, so it isn't logged
  ESP_LOGI(TAG, "Generated a new bridge token (sse%u)", this->host_index_);
}

void NukiBridge::reset_registration() {
  ESP_LOGW(TAG, "Registering as a new bridge. The lock is paired with the old one: unpair it and pair it again");
  this->cloud_disconnect();
  this->generate_autonomous_token();
  this->reconnect_interval_ms_ = RECONNECT_INTERVAL_MIN_MS;
  this->connect_attempted_ = false;
}

void NukiBridge::load_credentials() {
  uint32_t hash_base = fnv1_hash(this->preference_prefix_);

  this->token_pref_ = global_preferences->make_preference<uint8_t[37]>(hash_base + 1);
  this->host_pref_ = global_preferences->make_preference<uint8_t>(hash_base + 2);
  this->bridge_id_pref_ = global_preferences->make_preference<uint32_t>(hash_base + 3);

  std::string stored_token;
  uint8_t stored_host{0};
  uint32_t stored_bid{0};
  uint8_t token_buf[37]{};
  if (this->token_pref_.load(&token_buf)) {
    stored_token.assign(reinterpret_cast<char *>(token_buf), strnlen(reinterpret_cast<char *>(token_buf), 36));
  }
  this->host_pref_.load(&stored_host);
  this->bridge_id_pref_.load(&stored_bid);

  if (!this->ws_token_.empty()) {
    // Credentials from YAML win. If they are the stored ones and YAML gives no bridge id,
    // keep the id the cloud assigned to them earlier: asking again would get a new one,
    // and the lock is paired with this one.
    bool same = stored_token == this->ws_token_ && stored_host == this->host_index_;
    if (same && this->bridge_id_ == 0) {
      this->bridge_id_ = stored_bid;
    }
    if (!same || this->bridge_id_ != stored_bid) {
      this->save_credentials();
    }
    return;
  }

  if (!stored_token.empty() && stored_host > 0) {
    this->ws_token_ = stored_token;
    this->host_index_ = stored_host;
    this->bridge_id_ = stored_bid;
    ESP_LOGD(TAG, "Loaded bridge credentials from NVS");
  }
}

void NukiBridge::save_credentials() {
  uint8_t token_buf[37]{};
  size_t copy_len = std::min(this->ws_token_.size(), (size_t) 36);
  memcpy(token_buf, this->ws_token_.c_str(), copy_len);
  // Written right away: a lock paired with a bridge id that got lost in a reboot would
  // have to be paired again
  if (this->token_pref_.save(&token_buf) && this->host_pref_.save(&this->host_index_) &&
      this->bridge_id_pref_.save(&this->bridge_id_) && global_preferences->sync()) {
    ESP_LOGI(TAG, "Bridge credentials saved to NVS");
  } else {
    ESP_LOGE(TAG, "Bridge credentials could not be saved");
  }
}

void NukiBridge::set_cloud_state(BridgeCloudState state) {
  if (state == this->cloud_state_ && this->cloud_status_sensor_ != nullptr && this->cloud_status_sensor_->has_state()) {
    return;
  }
  this->cloud_state_ = state;
  if (this->cloud_status_sensor_) {
    this->cloud_status_sensor_->publish_state(cloud_state_name(state));
  }
}

const char *NukiBridge::cloud_state_name(BridgeCloudState state) {
  switch (state) {
    case BridgeCloudState::Disconnected: return "disconnected";
    case BridgeCloudState::Connecting:   return "connecting";
    case BridgeCloudState::Connected:    return "connected";
    case BridgeCloudState::Identified:   return "identified";
    case BridgeCloudState::Ready:        return "registered";
    case BridgeCloudState::Error:        return "error";
    default:                             return "unknown";
  }
}

void NukiBridge::fire_event(const char *type) {
#ifdef USE_EVENT
  if (this->cloud_event_) {
    this->cloud_event_->trigger(type);
  }
#endif
}

}  // namespace esphome::nuki_lock

#endif  // USE_NUKI_LOCK_BRIDGE
