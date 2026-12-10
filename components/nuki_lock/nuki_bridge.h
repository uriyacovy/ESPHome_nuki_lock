#pragma once
/**
 * @file nuki_bridge.h
 *
 * Nuki Bridge emulation over the Nuki cloud TLS WebSocket protocol.
 * Integrates into NukiLockComponent to proxy cloud commands and lock events.
 * Only built when `bridge:` is configured (USE_NUKI_LOCK_BRIDGE).
 */

#include "esphome/core/defines.h"

#ifdef USE_NUKI_LOCK_BRIDGE

#include "esphome/core/component.h"
#include "esphome/core/preferences.h"
#include "esphome/components/json/json_util.h"
#include "esphome/components/text_sensor/text_sensor.h"
#ifdef USE_EVENT
#include "esphome/components/event/event.h"
#endif

#include <esp_websocket_client.h>
#include <cstdint>
#include <string>
#include <deque>
#include <mutex>

namespace esphome::nuki_lock {

class NukiLockComponent;

// Cloud connection state
enum class BridgeCloudState : uint8_t {
  Disconnected,
  Connecting,
  Connected,    // WebSocket connected, awaiting BridgeIdResponse
  Identified,   // BridgeId confirmed
  Ready,        // PushNukis acknowledged — fully operational
  Error,        // Connection or cloud error; reconnects like Disconnected
};

// Who a relayed request came from. The cloud wants these fields back in every response.
struct BridgeRelayTarget {
  uint32_t app_id{0};
  uint32_t nuki_id{0};
  uint32_t device_type{0};

  bool operator==(const BridgeRelayTarget &other) const {
    return this->app_id == other.app_id && this->nuki_id == other.nuki_id && this->device_type == other.device_type;
  }
};

// Queued command from the cloud to relay to the lock
struct BridgeRelayRequest {
  std::string payload;          // base64, as sent by the cloud
  BridgeRelayTarget target;
  uint32_t ttl{0};              // seconds; 0 = no expiry
  uint32_t received_ms{0};
};

class NukiBridge {
 public:
  explicit NukiBridge(NukiLockComponent *parent, const std::string &preference_prefix = "nuki_br");

  void setup();
  void loop();
  void dump_config();

  // Configuration setters (from YAML or defaults)
  void set_ws_token(const std::string &token) { this->ws_token_ = token; }
  void set_host_index(uint8_t idx) { this->host_index_ = idx; }
  void set_bridge_id(uint32_t id) { this->bridge_id_ = id; }
  uint32_t get_bridge_id() const { return this->bridge_id_; }
  void set_nuki_id(uint32_t id) { this->nuki_id_ = id; }
  void set_device_type(uint8_t dt) { this->device_type_ = dt; }
  void set_cloud_status_sensor(text_sensor::TextSensor *s) { this->cloud_status_sensor_ = s; }
#ifdef USE_EVENT
  void set_cloud_event(event::Event *e) { this->cloud_event_ = e; }
#endif

  // Drops the cloud identity and registers as a new bridge. The lock is paired with the
  // old bridge id, so it has to be paired again afterwards.
  void reset_registration();

  // Called when NukiBle sees a lock state-changed advertisement
  void send_keyturner_event();
  // Called after the lock answered a status request; sends a keyturner event if one is owed
  void on_lock_reachable();
  // Called when the lock's config was read or the pairing changed: tells the cloud which
  // lock this bridge serves
  void announce_lock();

  bool is_ready() const { return this->cloud_state_ == BridgeCloudState::Ready; }
  // A request from the app is queued or waiting for the lock's first answer
  bool relay_pending() const { return this->relay_waiting_ || !this->relay_queue_.empty(); }
  BridgeCloudState get_cloud_state() const { return this->cloud_state_; }

 protected:
  NukiLockComponent *parent_{nullptr};
  std::string preference_prefix_;

  std::string ws_token_;
  uint8_t host_index_{0};
  uint32_t bridge_id_{0};
  uint32_t nuki_id_{0};
  uint8_t device_type_{4};
  uint32_t last_keyturner_event_ms_{0};
  // The cloud marks the lock offline after relay errors and only brings it back on a
  // keyturner event, so one is owed after a failure or an event dropped while not ready.
  bool keyturner_event_owed_{false};
  // The cloud was told about the lock in this session (see send_push_nukis_request())
  bool lock_announced_{false};
  bool repair_warning_logged_{false};

  text_sensor::TextSensor *cloud_status_sensor_{nullptr};
#ifdef USE_EVENT
  event::Event *cloud_event_{nullptr};
#endif

  // ── WebSocket Client ──
  static const uint32_t RECONNECT_INTERVAL_MIN_MS = 5000;
  static const uint32_t RECONNECT_INTERVAL_MAX_MS = 300000;
  BridgeCloudState cloud_state_{BridgeCloudState::Disconnected};
  esp_websocket_client_handle_t ws_client_{nullptr};
  uint32_t last_reconnect_ms_{0};
  uint32_t reconnect_interval_ms_{RECONNECT_INTERVAL_MIN_MS};
  bool connect_attempted_{false};

  void cloud_connect();
  void cloud_disconnect();
  void cloud_send(const json::json_build_t &build);
  void cloud_error(const char *reason);
  void set_cloud_state(BridgeCloudState state);
  static const char *cloud_state_name(BridgeCloudState state);

  // Message handlers
  void on_ws_connected();
  void on_ws_disconnected();
  void on_ws_data(const std::string &data);

  void send_bridge_id_request();
  void send_push_nukis_request();
  void send_get_time_request();
  void handle_bridge_id_response(JsonObject msg);
  void handle_push_nukis_response(JsonObject msg);
  void handle_keyturner_request(JsonObject msg);
  void handle_get_time_request(JsonObject msg);

  uint32_t lock_nuki_id() const;
  uint32_t lock_device_type() const;

  static void ws_event_handler(void *arg, esp_event_base_t base, int32_t event_id, void *event_data);

  // WebSocket events arrive on the websocket client's own task. Logging or publishing
  // entity state from there corrupts the API stream, so the handler only queues the
  // event and loop() handles it on the main task.
  struct WsEvent {
    int32_t id{0};
    int op_code{0};
    std::string data;
    int error_type{0};
    int handshake_status{0};
    unsigned tls_err{0};
    int sock_errno{0};
  };
  std::mutex ws_events_mutex_;
  std::deque<WsEvent> ws_events_;
  std::string ws_rx_buffer_;  // reassembles fragmented frames (websocket task only)
  void handle_ws_event(const WsEvent &ev);

  // ── Relay Queue ──
  std::deque<BridgeRelayRequest> relay_queue_;
  // The request sent to the lock last: waiting for its first answer, and where its
  // answers go. Once answered, only a request from the same app may follow directly.
  bool relay_waiting_{false};
  BridgeRelayTarget relay_target_;

  void relay_prune_queue();
  void relay_process_queue();
  void relay_send_response(const BridgeRelayTarget &target, const uint8_t *data, size_t len);
  void relay_send_error(const BridgeRelayTarget &target, const char *reason);

  // ── Registration & NVS ──
  void generate_autonomous_token();
  void load_credentials();
  void save_credentials();
  bool has_credentials() const { return !this->ws_token_.empty() && this->host_index_ > 0; }

  void fire_event(const char *type);

  ESPPreferenceObject token_pref_;
  ESPPreferenceObject host_pref_;
  ESPPreferenceObject bridge_id_pref_;
};

}  // namespace esphome::nuki_lock

#endif  // USE_NUKI_LOCK_BRIDGE
