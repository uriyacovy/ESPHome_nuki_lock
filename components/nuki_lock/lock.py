import logging
import re
from pathlib import Path
from esphome.core import CORE
import esphome.codegen as cg
import esphome.config_validation as cv
from esphome import automation
from esphome.components.esp32 import (
    add_idf_component,
    add_idf_sdkconfig_option,
    arduino_bundles_libsodium,
    request_tls,
    require_full_certificate_bundle,
)
from esphome.components.noise import LIBSODIUM_VERSION
from esphome.components import esp32_ble, esp32_ble_tracker, lock, binary_sensor, text_sensor, sensor, switch, button, number, select, event
from esphome.components.esp32_ble import BTLoggers
from esphome.const import (
    CONF_ID,
    CONF_TRIGGER_ID,
    ENTITY_CATEGORY_CONFIG,
    ENTITY_CATEGORY_DIAGNOSTIC,
    DEVICE_CLASS_CONNECTIVITY,
    DEVICE_CLASS_BATTERY,
    DEVICE_CLASS_BATTERY_CHARGING,
    DEVICE_CLASS_DOOR,
    DEVICE_CLASS_SWITCH,
    DEVICE_CLASS_SIGNAL_STRENGTH,
    DEVICE_CLASS_VOLTAGE,
    DEVICE_CLASS_CURRENT,
    UNIT_SECOND,
    UNIT_MINUTE,
    UNIT_DEGREES,
    UNIT_PERCENT,
    UNIT_DECIBEL_MILLIWATT,
    UNIT_VOLT,
    UNIT_MILLIAMP,
)
import esphome.final_validate as fv

LOGGER = logging.getLogger(__name__)

DEPENDENCIES = ["esp32_ble_tracker"]

# ESP-IDF component compiling the libsodium modules ESPHome's port leaves out
NUKI_SODIUM_DIR = Path(__file__).resolve().parent / "nuki_sodium"
# "event" and "json" are for the cloud bridge. They can't be loaded only when `bridge:` is set:
# AUTO_LOAD that depends on the config runs after the check of DEPENDENCIES, which
# esp32_ble_client has to satisfy here. Unused, neither ends up in the firmware.
AUTO_LOAD = ["binary_sensor", "text_sensor", "sensor", "switch", "button", "number", "select", "esp32_ble_client", "event", "json"]

CONF_CONNECTED_BINARY_SENSOR = "connected"
CONF_PAIRED_BINARY_SENSOR = "paired"
CONF_BATTERY_CRITICAL_BINARY_SENSOR = "battery_critical"
CONF_BATTERY_CHARGING_BINARY_SENSOR = "battery_charging"
CONF_KEYPAD_BATTERY_CRITICAL_BINARY_SENSOR = "keypad_battery_critical"
CONF_DOOR_SENSOR_BATTERY_CRITICAL_BINARY_SENSOR = "door_sensor_battery_critical"
CONF_DOOR_SENSOR_BINARY_SENSOR = "door_sensor"
CONF_REMOTE_ACCESS_CONNECTED_BINARY_SENSOR = "remote_access_connected"

CONF_BATTERY_LEVEL_SENSOR = "battery_level"
CONF_BATTERY_VOLTAGE_SENSOR = "battery_voltage"
CONF_BATTERY_DRAIN_SENSOR = "battery_drain"
CONF_MOTOR_CURRENT_SENSOR = "motor_current"
CONF_BT_SIGNAL_SENSOR = "bt_signal_strength"
CONF_WIFI_CONNECTION_STRENGTH_SENSOR = "wifi_connection_strength"

CONF_DOOR_SENSOR_STATE_TEXT_SENSOR = "door_sensor_state"
CONF_LAST_UNLOCK_USER_TEXT_SENSOR = "last_unlock_user"
CONF_LAST_LOCK_ACTION_TEXT_SENSOR = "last_lock_action"
CONF_LAST_LOCK_ACTION_TRIGGER_TEXT_SENSOR = "last_lock_action_trigger"
CONF_PIN_STATE_TEXT_SENSOR = "pin_status"
CONF_WIFI_CONNECTION_STATUS_TEXT_SENSOR = "wifi_connection_status"
CONF_MQTT_CONNECTION_STATUS_TEXT_SENSOR = "mqtt_connection_status"
CONF_THREAD_CONNECTION_STATUS_TEXT_SENSOR = "thread_connection_status"

CONF_UNPAIR_BUTTON = "unpair"
CONF_REQUEST_CALIBRATION_BUTTON = "request_calibration"

CONF_PAIRING_MODE_SWITCH = "pairing_mode"
CONF_BLUETOOTH_PAIRING_ENABLED_SWITCH = "bluetooth_pairing_enabled"
CONF_AUTO_UNLATCH_SWITCH = "auto_unlatch"
CONF_BUTTON_ENABLED_SWITCH = "button_enabled"
CONF_LED_ENABLED_SWITCH = "led_enabled"
CONF_NIGHT_MODE_ENABLED_SWITCH = "night_mode_enabled"
CONF_NIGHT_MODE_AUTO_LOCK_ENABLED_SWITCH = "night_mode_auto_lock_enabled"
CONF_NIGHT_MODE_AUTO_UNLOCK_DISABLED_SWITCH = "night_mode_auto_unlock_disabled"
CONF_NIGHT_MODE_IMMEDIATE_LOCK_ON_START_ENABLED_SWITCH = "night_mode_immediate_lock_on_start_enabled"
CONF_AUTO_LOCK_ENABLED_SWITCH = "auto_lock_enabled"
CONF_AUTO_UNLOCK_DISABLED_SWITCH = "auto_unlock_disabled"
CONF_IMMEDIATE_AUTO_LOCK_ENABLED_SWITCH = "immediate_auto_lock_enabled"
CONF_AUTO_UPDATE_ENABLED_SWITCH = "auto_update_enabled"
CONF_SINGLE_LOCK_ENABLED_SWITCH = "single_lock_enabled"
CONF_DST_MODE_ENABLED_SWITCH = "dst_mode_enabled"
CONF_AUTO_BATTERY_TYPE_DETECTION_ENABLED_SWITCH = "auto_battery_type_detection_enabled"
CONF_SLOW_SPEED_DURING_NIGHT_MODE_ENABLED_SWITCH = "slow_speed_during_night_mode_enabled"
CONF_DETACHED_CYLINDER_ENABLED_SWITCH = "detached_cylinder_enabled"
CONF_LOGGING_ENABLED_SWITCH = "logging_enabled"

CONF_SINGLE_BUTTON_PRESS_ACTION_SELECT = "single_buton_press_action"
CONF_DOUBLE_BUTTON_PRESS_ACTION_SELECT = "double_buton_press_action"
CONF_FOB_ACTION_1_SELECT = "fob_action_1"
CONF_FOB_ACTION_2_SELECT = "fob_action_2"
CONF_FOB_ACTION_3_SELECT = "fob_action_3"
CONF_TIMEZONE_SELECT = "timezone"
CONF_ADVERTISING_MODE_SELECT = "advertising_mode"
CONF_BATTERY_TYPE_SELECT = "battery_type"
CONF_MOTOR_SPEED_SELECT = "motor_speed"

CONF_LED_BRIGHTNESS_NUMBER = "led_brightness"
CONF_TIMEZONE_OFFSET_NUMBER = "timezone_offset"
CONF_LOCK_N_GO_TIMEOUT_NUMBER = "lock_n_go_timeout"
CONF_AUTO_LOCK_TIMEOUT_NUMBER = "auto_lock_timeout"
CONF_UNLATCH_DURATION_NUMBER = "unlatch_duration"
CONF_UNLOCKED_POSITION_OFFSET_NUMBER = "unlocked_position_offset"
CONF_LOCKED_POSITION_OFFSET_NUMBER = "locked_position_offset"
CONF_SINGLE_LOCKED_POSITION_OFFSET_NUMBER = "single_locked_position_offset"
CONF_UNLOCKED_TO_LOCKED_TRANSITION_OFFSET_NUMBER = "unlocked_to_locked_transition_offset"

CONF_BUTTON_PRESS_ACTION_SELECT_OPTIONS = [
    "Intelligent",
    "Unlock",
    "Lock",
    "Open door",
    "Lock 'n' Go",
    "Show state",
    "No action",
]

CONF_FOB_ACTION_SELECT_OPTIONS = [
    "Unlock",
    "Lock",
    "Lock 'n' Go",
    "Intelligent",
    "No action"
]

CONF_MOTOR_SPEED_SELECT_OPTIONS = [
    "Standard",
    "Insane",
    "Gentle"
]

CONF_TIMEZONE_SELECT_OPTIONS = [
    "Africa/Cairo",
    "Africa/Lagos",
    "Africa/Maputo",
    "Africa/Nairobi",
    "America/Anchorage",
    "America/Argentina/Buenos_Aires",
    "America/Chicago",
    "America/Denver",
    "America/Halifax",
    "America/Los_Angeles",
    "America/Manaus",
    "America/Mexico_City",
    "America/New_York",
    "America/Phoenix",
    "America/Regina",
    "America/Santiago",
    "America/Sao_Paulo",
    "America/St_Johns",
    "Asia/Bangkok",
    "Asia/Dubai",
    "Asia/Hong_Kong",
    "Asia/Jerusalem",
    "Asia/Karachi",
    "Asia/Kathmandu",
    "Asia/Kolkata",
    "Asia/Riyadh",
    "Asia/Seoul",
    "Asia/Shanghai",
    "Asia/Tehran",
    "Asia/Tokyo",
    "Asia/Yangon",
    "Australia/Adelaide",
    "Australia/Brisbane",
    "Australia/Darwin",
    "Australia/Hobart",
    "Australia/Perth",
    "Australia/Sydney",
    "Europe/Berlin",
    "Europe/Helsinki",
    "Europe/Istanbul",
    "Europe/London",
    "Europe/Moscow",
    "Pacific/Auckland",
    "Pacific/Guam",
    "Pacific/Honolulu",
    "Pacific/Pago_Pago",
    "None"
]

CONF_ADVERTISING_MODE_SELECT_OPTIONS = [
    "Automatic",
    "Normal",
    "Slow", 
    "Slowest"
]

CONF_BATTERY_TYPE_SELECT_OPTIONS = [
    "Alkali",
    "Accumulators",
    "Lithium"
]

CONF_PAIRING_AS_APP = "pairing_as_app"
CONF_SECURITY_PIN = "security_pin"
CONF_QUERY_INTERVAL_CONFIG = "query_interval_config"
CONF_QUERY_INTERVAL_AUTH_DATA = "query_interval_auth_data"
CONF_QUERY_INTERVAL_BATTERY_REPORT = "query_interval_battery_report"
CONF_COMMAND_RETRIES = "command_retries"
CONF_COMMAND_RETRY_DELAY = "command_retry_delay"
CONF_CONFIG_CACHE_TTL = "config_cache_ttl"
CONF_DEBUG = "debug"
CONF_DEBUG_CONNECT = "connect"
CONF_DEBUG_COMMUNICATION = "communication"
CONF_DEBUG_READABLE_DATA = "readable_data"
CONF_DEBUG_HEX_DATA = "hex_data"
CONF_DEBUG_COMMAND = "command"
CONF_DOOR_SENSOR_INPUT = "door_sensor_input"
CONF_BLE_GENERAL_TIMEOUT = "ble_general_timeout"
CONF_BLE_COMMAND_TIMEOUT = "ble_command_timeout"
CONF_BLE_ACTION_TIMEOUT = "ble_action_timeout"
CONF_PAIRING_MODE_TIMEOUT = "pairing_mode_timeout"
CONF_EVENT = "event"

CONF_HYBRID_MODE = "hybrid_mode"
CONF_HYBRID_TOPIC_PREFIX = "topic_prefix"
CONF_HYBRID_SEND_ACTIONS = "send_actions"
CONF_HYBRID_BLE_FALLBACK = "ble_fallback"
CONF_HYBRID_FALLBACK_TIMEOUT = "fallback_timeout"
CONF_HYBRID_OFFLINE_UPDATE_INTERVAL = "offline_update_interval"
CONF_HYBRID_CONNECTED_BINARY_SENSOR = "connected"

CONF_BRIDGE = "bridge"
CONF_HOST_INDEX = "host_index"
CONF_WS_TOKEN = "ws_token"
CONF_BRIDGE_ID = "bridge_id"
CONF_NUKI_ID = "nuki_id"
CONF_DEVICE_TYPE = "device_type"
CONF_CLOUD_STATUS = "cloud_status"
CONF_CLOUD_EVENT = "cloud_event"
CONF_RESET_REGISTRATION_BUTTON = "reset_registration"

CONF_ON_PAIRING_MODE_ON = "on_pairing_mode_on_action"
CONF_ON_PAIRING_MODE_OFF = "on_pairing_mode_off_action"
CONF_ON_PAIRED = "on_paired_action"
CONF_ON_EVENT_LOG = "on_event_log_action"

nuki_lock_ns = cg.esphome_ns.namespace('nuki_lock')
NukiLockComponent = nuki_lock_ns.class_('NukiLockComponent', lock.Lock, cg.Component)

# Buttons
NukiLockUnpairButton = nuki_lock_ns.class_("NukiLockUnpairButton", button.Button, cg.Component)
NukiLockRequestCalibrationButton = nuki_lock_ns.class_("NukiLockRequestCalibrationButton", button.Button, cg.Component)
NukiLockResetBridgeRegistrationButton = nuki_lock_ns.class_("NukiLockResetBridgeRegistrationButton", button.Button, cg.Component)

# Bridge
NukiBridge = nuki_lock_ns.class_("NukiBridge")

# Switches
NukiLockPairingModeSwitch = nuki_lock_ns.class_("NukiLockPairingModeSwitch", switch.Switch, cg.Component)
NukiLockBluetoothPairingEnabledSwitch = nuki_lock_ns.class_("NukiLockBluetoothPairingEnabledSwitch", switch.Switch, cg.Component)
NukiLockAutoUnlatchEnabledSwitch = nuki_lock_ns.class_("NukiLockAutoUnlatchEnabledSwitch", switch.Switch, cg.Component)
NukiLockButtonEnabledSwitch = nuki_lock_ns.class_("NukiLockButtonEnabledSwitch", switch.Switch, cg.Component)
NukiLockLedEnabledSwitch = nuki_lock_ns.class_("NukiLockLedEnabledSwitch", switch.Switch, cg.Component)
NukiLockNightModeEnabledSwitch = nuki_lock_ns.class_("NukiLockNightModeEnabledSwitch", switch.Switch, cg.Component)
NukiLockNightModeAutoLockEnabledSwitch = nuki_lock_ns.class_("NukiLockNightModeAutoLockEnabledSwitch", switch.Switch, cg.Component)
NukiLockNightModeAutoUnlockDisabledSwitch = nuki_lock_ns.class_("NukiLockNightModeAutoUnlockDisabledSwitch", switch.Switch, cg.Component)
NukiLockNightModeImmediateLockOnStartEnabledSwitch = nuki_lock_ns.class_("NukiLockNightModeImmediateLockOnStartEnabledSwitch", switch.Switch, cg.Component)
NukiLockAutoLockEnabledSwitch = nuki_lock_ns.class_("NukiLockAutoLockEnabledSwitch", switch.Switch, cg.Component)
NukiLockAutoUnlockDisabledSwitch = nuki_lock_ns.class_("NukiLockAutoUnlockDisabledSwitch", switch.Switch, cg.Component)
NukiLockImmediateAutoLockEnabledSwitch = nuki_lock_ns.class_("NukiLockImmediateAutoLockEnabledSwitch", switch.Switch, cg.Component)
NukiLockAutoUpdateEnabledSwitch = nuki_lock_ns.class_("NukiLockAutoUpdateEnabledSwitch", switch.Switch, cg.Component)
NukiLockSingleLockEnabledSwitch = nuki_lock_ns.class_("NukiLockSingleLockEnabledSwitch", switch.Switch, cg.Component)
NukiLockDstModeEnabledSwitch = nuki_lock_ns.class_("NukiLockDstModeEnabledSwitch", switch.Switch, cg.Component)
NukiLockAutoBatteryTypeDetectionEnabledSwitch = nuki_lock_ns.class_("NukiLockAutoBatteryTypeDetectionEnabledSwitch", switch.Switch, cg.Component)
NukiLockSlowSpeedDuringNightModeEnabledSwitch = nuki_lock_ns.class_("NukiLockSlowSpeedDuringNightModeEnabledSwitch", switch.Switch, cg.Component)
NukiLockDetachedCylinderEnabledSwitch = nuki_lock_ns.class_("NukiLockDetachedCylinderEnabledSwitch", switch.Switch, cg.Component)
NukiLockLoggingEnabledSwitch = nuki_lock_ns.class_("NukiLockLoggingEnabledSwitch", switch.Switch, cg.Component)

# Number Inputs
NukiLockLedBrightnessNumber = nuki_lock_ns.class_("NukiLockLedBrightnessNumber", number.Number, cg.Component)
NukiLockTimeZoneOffsetNumber = nuki_lock_ns.class_("NukiLockTimeZoneOffsetNumber", number.Number, cg.Component)
NukiLockLockNGoTimeoutNumber = nuki_lock_ns.class_("NukiLockLockNGoTimeoutNumber", number.Number, cg.Component)
NukiLockAutoLockTimeoutNumber = nuki_lock_ns.class_("NukiLockAutoLockTimeoutNumber", number.Number, cg.Component)
NukiLockUnlatchDurationNumber = nuki_lock_ns.class_("NukiLockUnlatchDurationNumber", number.Number, cg.Component)
NukiLockUnlockedPositionOffsetDegreesNumber = nuki_lock_ns.class_("NukiLockUnlockedPositionOffsetDegreesNumber", number.Number, cg.Component)
NukiLockLockedPositionOffsetDegreesNumber = nuki_lock_ns.class_("NukiLockLockedPositionOffsetDegreesNumber", number.Number, cg.Component)
NukiLockSingleLockedPositionOffsetDegreesNumber = nuki_lock_ns.class_("NukiLockSingleLockedPositionOffsetDegreesNumber", number.Number, cg.Component)
NukiLockUnlockedToLockedTransitionOffsetDegreesNumber = nuki_lock_ns.class_("NukiLockUnlockedToLockedTransitionOffsetDegreesNumber", number.Number, cg.Component)

# Selects
NukiLockSingleButtonPressActionSelect = nuki_lock_ns.class_("NukiLockSingleButtonPressActionSelect", select.Select, cg.Component)
NukiLockDoubleButtonPressActionSelect = nuki_lock_ns.class_("NukiLockDoubleButtonPressActionSelect", select.Select, cg.Component)
NukiLockFobAction1Select = nuki_lock_ns.class_("NukiLockFobAction1Select", select.Select, cg.Component)
NukiLockFobAction2Select = nuki_lock_ns.class_("NukiLockFobAction2Select", select.Select, cg.Component)
NukiLockFobAction3Select = nuki_lock_ns.class_("NukiLockFobAction3Select", select.Select, cg.Component)
NukiLockTimeZoneSelect = nuki_lock_ns.class_("NukiLockTimeZoneSelect", select.Select, cg.Component)
NukiLockAdvertisingModeSelect = nuki_lock_ns.class_("NukiLockAdvertisingModeSelect", select.Select, cg.Component)
NukiLockBatteryTypeSelect = nuki_lock_ns.class_("NukiLockBatteryTypeSelect", select.Select, cg.Component)
NukiLockMotorSpeedSelect = nuki_lock_ns.class_("NukiLockMotorSpeedSelect", select.Select, cg.Component)

# Actions
NukiLockUnpairAction = nuki_lock_ns.class_(
    "NukiLockUnpairAction", automation.Action, cg.Parented.template(NukiLockComponent)
)

NukiLockRequestCalibrationAction = nuki_lock_ns.class_(
    "NukiLockRequestCalibrationAction", automation.Action, cg.Parented.template(NukiLockComponent)
)

NukiLockPairingModeAction = nuki_lock_ns.class_(
    "NukiLockPairingModeAction", automation.Action, cg.Parented.template(NukiLockComponent)
)

NukiLockSecurityPinAction = nuki_lock_ns.class_(
    "NukiLockSecurityPinAction", automation.Action, cg.Parented.template(NukiLockComponent)
)

# Conditions
NukiLockConnectedCondition = nuki_lock_ns.class_(
    "NukiLockConnectedCondition", automation.Condition, cg.Parented.template(NukiLockComponent)
)

NukiLockPairedCondition = nuki_lock_ns.class_(
    "NukiLockPairedCondition", automation.Condition, cg.Parented.template(NukiLockComponent)
)

# Triggers
LogEntry = nuki_lock_ns.struct('LogEntry')

PairingModeOnTrigger = nuki_lock_ns.class_("PairingModeOnTrigger", automation.Trigger.template())
PairingModeOffTrigger = nuki_lock_ns.class_("PairingModeOffTrigger", automation.Trigger.template())
PairedTrigger = nuki_lock_ns.class_("PairedTrigger", automation.Trigger.template())
EventLogReceivedTrigger = nuki_lock_ns.class_("EventLogReceivedTrigger", automation.Trigger.template())

# The id is sent to the lock as authorization name, which has a fixed 32 byte field
DEVICE_NAME_MAX_LEN = 32


def _validate_bridge_token(value):
    value = cv.string_strict(value)
    # It is stored as 36 characters and sent as a URL parameter
    if not re.fullmatch(r"[A-Za-z0-9._~-]{1,36}", value):
        raise cv.Invalid("ws_token has to be 1 to 36 characters out of A-Z, a-z, 0-9, '-', '.', '_' and '~'")
    return value


def _validate_bridge(config):
    if (CONF_WS_TOKEN in config) != (CONF_HOST_INDEX in config):
        raise cv.Invalid(f"'{CONF_WS_TOKEN}' and '{CONF_HOST_INDEX}' have to be set together")
    if CONF_BRIDGE_ID in config and CONF_WS_TOKEN not in config:
        raise cv.Invalid(f"'{CONF_BRIDGE_ID}' needs the '{CONF_WS_TOKEN}' and '{CONF_HOST_INDEX}' it was assigned for")
    return config


def _validate_device_name(config):
    # Generated ids aren't assigned yet at this point; nuki_ble.cpp truncates those if needed
    device_id = config[CONF_ID]
    if device_id.is_manual and len(device_id.id) > DEVICE_NAME_MAX_LEN:
        raise cv.Invalid(
            f"The id is shown as name in the Nuki app and can have at most {DEVICE_NAME_MAX_LEN} characters",
            path=[CONF_ID],
        )
    return config


CONFIG_SCHEMA = cv.All(
    lock.lock_schema(NukiLockComponent).extend(
        esp32_ble_tracker.ESP_BLE_DEVICE_SCHEMA
    ).extend(
        {
            cv.Optional(CONF_CONNECTED_BINARY_SENSOR): binary_sensor.binary_sensor_schema(
                device_class=DEVICE_CLASS_CONNECTIVITY,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:link"
            ),
            cv.Optional(CONF_PAIRED_BINARY_SENSOR): binary_sensor.binary_sensor_schema(
                device_class=DEVICE_CLASS_CONNECTIVITY,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:link"
            ),
            cv.Optional(CONF_BATTERY_CRITICAL_BINARY_SENSOR): binary_sensor.binary_sensor_schema(
                device_class=DEVICE_CLASS_BATTERY,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:battery-alert-variant-outline",
            ),
            cv.Optional(CONF_BATTERY_CHARGING_BINARY_SENSOR): binary_sensor.binary_sensor_schema(
                device_class=DEVICE_CLASS_BATTERY_CHARGING,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:battery-charging",
            ),
            cv.Optional(CONF_KEYPAD_BATTERY_CRITICAL_BINARY_SENSOR): binary_sensor.binary_sensor_schema(
                device_class=DEVICE_CLASS_BATTERY,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:battery-alert-variant-outline",
            ),
            cv.Optional(CONF_DOOR_SENSOR_BATTERY_CRITICAL_BINARY_SENSOR): binary_sensor.binary_sensor_schema(
                device_class=DEVICE_CLASS_BATTERY,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:battery-alert-variant-outline",
            ),
            cv.Optional(CONF_DOOR_SENSOR_BINARY_SENSOR): binary_sensor.binary_sensor_schema(
                device_class=DEVICE_CLASS_DOOR,
                icon="mdi:door-open",
            ),
            # Whether the lock's remote-access (cloud/SSE) uplink is currently connected,
            # via any transport (bridge, the lock's own WiFi, or Thread) - 4th Generation/
            # Ultra only.
            cv.Optional(CONF_REMOTE_ACCESS_CONNECTED_BINARY_SENSOR): binary_sensor.binary_sensor_schema(
                device_class=DEVICE_CLASS_CONNECTIVITY,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:cloud-check-outline",
            ),
            cv.Optional(CONF_DOOR_SENSOR_STATE_TEXT_SENSOR): text_sensor.text_sensor_schema(
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:door-open",
            ),
            cv.Optional(CONF_LAST_UNLOCK_USER_TEXT_SENSOR):  text_sensor.text_sensor_schema(
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:account-clock"
            ),
            cv.Optional(CONF_LAST_LOCK_ACTION_TEXT_SENSOR):  text_sensor.text_sensor_schema(
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:account-clock"
            ),
            cv.Optional(CONF_PIN_STATE_TEXT_SENSOR):  text_sensor.text_sensor_schema(
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:shield-key"
            ),
            cv.Optional(CONF_LAST_LOCK_ACTION_TRIGGER_TEXT_SENSOR):  text_sensor.text_sensor_schema(
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:account-clock"
            ),
            # WiFi/MQTT/Thread connection status of the Smart Lock's own built-in
            # connectivity (4th Generation/Ultra only).
            cv.Optional(CONF_WIFI_CONNECTION_STATUS_TEXT_SENSOR): text_sensor.text_sensor_schema(
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:wifi"
            ),
            cv.Optional(CONF_MQTT_CONNECTION_STATUS_TEXT_SENSOR): text_sensor.text_sensor_schema(
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:upload-network"
            ),
            cv.Optional(CONF_THREAD_CONNECTION_STATUS_TEXT_SENSOR): text_sensor.text_sensor_schema(
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                icon="mdi:thread"
            ),
            cv.Optional(CONF_BATTERY_LEVEL_SENSOR): sensor.sensor_schema(
                device_class=DEVICE_CLASS_BATTERY,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                unit_of_measurement=UNIT_PERCENT,
                icon="mdi:battery-50",
            ),
            # These three come from a separate, less frequently polled BLE command
            # (request_battery_report) than battery_level/battery_critical (which piggyback
            # on the regular status poll) - see query_interval_battery_report below.
            cv.Optional(CONF_BATTERY_VOLTAGE_SENSOR): sensor.sensor_schema(
                device_class=DEVICE_CLASS_VOLTAGE,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                unit_of_measurement=UNIT_VOLT,
                accuracy_decimals=3,
                icon="mdi:battery-sync-outline",
            ),
            cv.Optional(CONF_BATTERY_DRAIN_SENSOR): sensor.sensor_schema(
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                unit_of_measurement="mWs",
                icon="mdi:battery-arrow-down-outline",
            ),
            cv.Optional(CONF_MOTOR_CURRENT_SENSOR): sensor.sensor_schema(
                device_class=DEVICE_CLASS_CURRENT,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                unit_of_measurement=UNIT_MILLIAMP,
                icon="mdi:engine-outline",
            ),
            cv.Optional(CONF_BT_SIGNAL_SENSOR): sensor.sensor_schema(
                device_class=DEVICE_CLASS_SIGNAL_STRENGTH,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                unit_of_measurement=UNIT_DECIBEL_MILLIWATT,
                icon="mdi:bluetooth-audio"
            ),
            # The Smart Lock's own WiFi connection to its router (4th Generation/Ultra
            # only, which have a built-in WiFi chip) - unrelated to bt_signal_strength
            # above, which is our ESP32's own BLE connection to the lock.
            cv.Optional(CONF_WIFI_CONNECTION_STRENGTH_SENSOR): sensor.sensor_schema(
                device_class=DEVICE_CLASS_SIGNAL_STRENGTH,
                entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                unit_of_measurement=UNIT_DECIBEL_MILLIWATT,
                icon="mdi:wifi"
            ),
            cv.Optional(CONF_UNPAIR_BUTTON): button.button_schema(
                NukiLockUnpairButton,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:link-off",
            ),
            cv.Optional(CONF_REQUEST_CALIBRATION_BUTTON): button.button_schema(
                NukiLockRequestCalibrationButton,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:progress-wrench",
            ),
            cv.Optional(CONF_PAIRING_MODE_SWITCH): switch.switch_schema(
                NukiLockPairingModeSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:bluetooth"
            ),
            cv.Optional(CONF_BLUETOOTH_PAIRING_ENABLED_SWITCH): switch.switch_schema(
                NukiLockBluetoothPairingEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:bluetooth"
            ),
            cv.Optional(CONF_BUTTON_ENABLED_SWITCH): switch.switch_schema(
                NukiLockButtonEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:radiobox-marked"
            ),
            cv.Optional(CONF_AUTO_UNLATCH_SWITCH): switch.switch_schema(
                NukiLockAutoUnlatchEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:auto-upload"
            ),
            cv.Optional(CONF_LED_ENABLED_SWITCH): switch.switch_schema(
                NukiLockLedEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:led-on"
            ),
            cv.Optional(CONF_NIGHT_MODE_ENABLED_SWITCH): switch.switch_schema(
                NukiLockNightModeEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:shield-moon",
            ),
            cv.Optional(CONF_NIGHT_MODE_AUTO_LOCK_ENABLED_SWITCH): switch.switch_schema(
                NukiLockNightModeAutoLockEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:lock-clock"
            ),
            cv.Optional(CONF_NIGHT_MODE_AUTO_UNLOCK_DISABLED_SWITCH): switch.switch_schema(
                NukiLockNightModeAutoUnlockDisabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:lock-remove"
            ),
            cv.Optional(CONF_NIGHT_MODE_IMMEDIATE_LOCK_ON_START_ENABLED_SWITCH): switch.switch_schema(
                NukiLockNightModeImmediateLockOnStartEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:lock-alert"
            ),
            cv.Optional(CONF_AUTO_LOCK_ENABLED_SWITCH): switch.switch_schema(
                NukiLockAutoLockEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:lock-clock"
            ),
            cv.Optional(CONF_AUTO_UNLOCK_DISABLED_SWITCH): switch.switch_schema(
                NukiLockAutoUnlockDisabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:lock-remove"
            ),
            cv.Optional(CONF_IMMEDIATE_AUTO_LOCK_ENABLED_SWITCH): switch.switch_schema(
                NukiLockImmediateAutoLockEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:lock-alert" 
            ),
            cv.Optional(CONF_AUTO_UPDATE_ENABLED_SWITCH): switch.switch_schema(
                NukiLockAutoUpdateEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:auto-download",
            ),
            cv.Optional(CONF_SINGLE_LOCK_ENABLED_SWITCH): switch.switch_schema(
                NukiLockSingleLockEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:lock-plus",
            ),
            cv.Optional(CONF_DST_MODE_ENABLED_SWITCH): switch.switch_schema(
                NukiLockDstModeEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:sun-clock",
            ),
            cv.Optional(CONF_AUTO_BATTERY_TYPE_DETECTION_ENABLED_SWITCH): switch.switch_schema(
                NukiLockAutoBatteryTypeDetectionEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:battery-check",
            ),
            cv.Optional(CONF_SLOW_SPEED_DURING_NIGHT_MODE_ENABLED_SWITCH): switch.switch_schema(
                NukiLockSlowSpeedDuringNightModeEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:speedometer-slow",
            ),
            cv.Optional(CONF_DETACHED_CYLINDER_ENABLED_SWITCH): switch.switch_schema(
                NukiLockDetachedCylinderEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:rotate-orbit",
            ),
            cv.Optional(CONF_LOGGING_ENABLED_SWITCH): switch.switch_schema(
                NukiLockLoggingEnabledSwitch,
                device_class=DEVICE_CLASS_SWITCH,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:math-log",
            ),
            cv.Optional(CONF_LED_BRIGHTNESS_NUMBER): number.number_schema(
                NukiLockLedBrightnessNumber,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:brightness-6",
            ),
            cv.Optional(CONF_TIMEZONE_OFFSET_NUMBER): number.number_schema(
                NukiLockTimeZoneOffsetNumber,
                unit_of_measurement=UNIT_MINUTE,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:clock-end",
            ),
            cv.Optional(CONF_LOCK_N_GO_TIMEOUT_NUMBER): number.number_schema(
                NukiLockLockNGoTimeoutNumber,
                unit_of_measurement=UNIT_SECOND,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:clock-end",
            ),
            cv.Optional(CONF_AUTO_LOCK_TIMEOUT_NUMBER): number.number_schema(
                NukiLockAutoLockTimeoutNumber,
                unit_of_measurement=UNIT_SECOND,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:clock-end",
            ),
            cv.Optional(CONF_UNLATCH_DURATION_NUMBER): number.number_schema(
                NukiLockUnlatchDurationNumber,
                unit_of_measurement=UNIT_SECOND,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:clock-end",
            ),
            cv.Optional(CONF_UNLOCKED_POSITION_OFFSET_NUMBER): number.number_schema(
                NukiLockUnlockedPositionOffsetDegreesNumber,
                unit_of_measurement=UNIT_DEGREES,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:horizontal-rotate-clockwise",
            ),
            cv.Optional(CONF_LOCKED_POSITION_OFFSET_NUMBER): number.number_schema(
                NukiLockLockedPositionOffsetDegreesNumber,
                unit_of_measurement=UNIT_DEGREES,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:horizontal-rotate-clockwise",
            ),
            cv.Optional(CONF_SINGLE_LOCKED_POSITION_OFFSET_NUMBER): number.number_schema(
                NukiLockSingleLockedPositionOffsetDegreesNumber,
                unit_of_measurement=UNIT_DEGREES,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:horizontal-rotate-clockwise",
            ),
            cv.Optional(CONF_UNLOCKED_TO_LOCKED_TRANSITION_OFFSET_NUMBER): number.number_schema(
                NukiLockUnlockedToLockedTransitionOffsetDegreesNumber,
                unit_of_measurement=UNIT_DEGREES,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:horizontal-rotate-clockwise",
            ),
            cv.Optional(CONF_SINGLE_BUTTON_PRESS_ACTION_SELECT): select.select_schema(
                NukiLockSingleButtonPressActionSelect,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:gesture-tap",
            ),
            cv.Optional(CONF_DOUBLE_BUTTON_PRESS_ACTION_SELECT): select.select_schema(
                NukiLockDoubleButtonPressActionSelect,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:gesture-tap",
            ),
            cv.Optional(CONF_FOB_ACTION_1_SELECT): select.select_schema(
                NukiLockFobAction1Select,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:gesture-tap",
            ),
            cv.Optional(CONF_FOB_ACTION_2_SELECT): select.select_schema(
                NukiLockFobAction2Select,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:gesture-tap",
            ),
            cv.Optional(CONF_FOB_ACTION_3_SELECT): select.select_schema(
                NukiLockFobAction3Select,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:gesture-tap",
            ),
            cv.Optional(CONF_TIMEZONE_SELECT): select.select_schema(
                NukiLockTimeZoneSelect,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:map-clock",
            ),
            cv.Optional(CONF_ADVERTISING_MODE_SELECT): select.select_schema(
                NukiLockAdvertisingModeSelect,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:timer-cog",
            ),
            cv.Optional(CONF_BATTERY_TYPE_SELECT): select.select_schema(
                NukiLockBatteryTypeSelect,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:battery",
            ),
            cv.Optional(CONF_MOTOR_SPEED_SELECT): select.select_schema(
                NukiLockMotorSpeedSelect,
                entity_category=ENTITY_CATEGORY_CONFIG,
                icon="mdi:speedometer-medium",
            ),
            cv.Optional(CONF_PAIRING_AS_APP, default="false"): cv.templatable(cv.boolean),
            cv.Optional(CONF_PAIRING_MODE_TIMEOUT, default="300s"): cv.positive_time_period_seconds,
            cv.Optional(CONF_EVENT, default="none"): cv.string,
            cv.Optional(CONF_SECURITY_PIN, default="0"): cv.templatable(cv.uint32_t),
            cv.Optional(CONF_QUERY_INTERVAL_CONFIG, default="3600s"): cv.positive_time_period_seconds,
            cv.Optional(CONF_QUERY_INTERVAL_AUTH_DATA, default="3600s"): cv.positive_time_period_seconds,
            cv.Optional(CONF_QUERY_INTERVAL_BATTERY_REPORT, default="3600s"): cv.positive_time_period_seconds,
            cv.Optional(CONF_BLE_GENERAL_TIMEOUT, default="3s"): cv.positive_time_period_seconds,
            # 3s was too tight for the CmdSent/Accept->Complete wait specifically (the lock's
            # motor movement needs to finish before it reports back) - repeatedly observed in
            # testing to cost a full wasted connection retry cycle when hit. 10s gives enough
            # margin without making a genuine failure take too long to surface.
            cv.Optional(CONF_BLE_COMMAND_TIMEOUT, default="10s"): cv.positive_time_period_seconds,
            # How long an accepted action may take until the device reports it complete. Its
            # own option because an Opener only reports complete once the electric strike was
            # released again, which takes longer than a command that changes a setting.
            cv.Optional(CONF_BLE_ACTION_TIMEOUT, default="15s"): cv.positive_time_period_seconds,
            # Applies to lock actions (lock/unlock/...) and queued commands (switches, numbers,
            # selects, keypad management) alike if the lock reports a failure (not a BLE
            # connection/timeout error, which is handled separately above).
            cv.Optional(CONF_COMMAND_RETRIES, default=5): cv.uint8_t,
            cv.Optional(CONF_COMMAND_RETRY_DELAY, default="1s"): cv.positive_time_period_milliseconds,
            # If a Config/AdvancedConfig setter (set_fob_action, enable_auto_unlatch, ...) has
            # a snapshot fetched within this long, it's reused instead of fetching a fresh one
            # before writing the single changed field back - fewer BLE round-trips, at the risk
            # of overwriting a change made elsewhere (Nuki app, another authorized device) in
            # that window. 0 always fetches fresh.
            cv.Optional(CONF_CONFIG_CACHE_TTL, default="1min"): cv.positive_time_period_seconds,
            # Extra debug logging of the BLE protocol (logged at DEBUG level)
            cv.Optional(CONF_DEBUG, default={}): cv.Schema(
                {
                    # Connection, pairing, credentials and advertisements
                    cv.Optional(CONF_DEBUG_CONNECT, default=False): cv.boolean,
                    # Command state machines (challenge, accept, complete)
                    cv.Optional(CONF_DEBUG_COMMUNICATION, default=False): cv.boolean,
                    # Received data decoded (states, config, log entries, ...)
                    cv.Optional(CONF_DEBUG_READABLE_DATA, default=False): cv.boolean,
                    # Raw data as hex dumps
                    cv.Optional(CONF_DEBUG_HEX_DATA, default=False): cv.boolean,
                    # Keypad code retrieval progress
                    cv.Optional(CONF_DEBUG_COMMAND, default=False): cv.boolean,
                }
            ),
            # Door sensor emulation: every state of this binary sensor (true = open) is
            # reported to the lock
            cv.Optional(CONF_DOOR_SENSOR_INPUT): cv.use_id(binary_sensor.BinarySensor),
            # Hybrid mode: receive state changes from the lock's own official MQTT topics
            # (WiFi/Thread locks, MQTT enabled in the Nuki app on the same broker) - see
            # nuki_hybrid.cpp. Requires pairing as app.
            cv.Optional(CONF_HYBRID_MODE): cv.All(
                cv.Schema(
                    {
                        # Defaults to "nuki/<Nuki ID in hex>", the lock's own topic path
                        cv.Optional(CONF_HYBRID_TOPIC_PREFIX): cv.All(cv.string_strict, cv.Length(min=1, max=48)),
                        # Send lock actions over MQTT too (needs "Allow locking" in the Nuki app)
                        cv.Optional(CONF_HYBRID_SEND_ACTIONS, default=False): cv.boolean,
                        # Retry a lock action over BLE if the lock doesn't confirm it in time
                        cv.Optional(CONF_HYBRID_BLE_FALLBACK, default=True): cv.boolean,
                        cv.Optional(CONF_HYBRID_FALLBACK_TIMEOUT, default="2s"): cv.positive_time_period_milliseconds,
                        # Status polling over BLE while the lock's MQTT connection is offline, 0 disables
                        cv.Optional(CONF_HYBRID_OFFLINE_UPDATE_INTERVAL, default="10min"): cv.positive_time_period_seconds,
                        cv.Optional(CONF_HYBRID_CONNECTED_BINARY_SENSOR): binary_sensor.binary_sensor_schema(
                            device_class=DEVICE_CLASS_CONNECTIVITY,
                            entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                            icon="mdi:lan-connect",
                        ),
                    }
                ),
                cv.requires_component("mqtt"),
            ),
            cv.Optional(CONF_BRIDGE): cv.All(
                cv.Schema(
                    {
                        cv.GenerateID(): cv.declare_id(NukiBridge),
                        # Identity of an existing registration; without it the bridge registers itself
                        cv.Optional(CONF_HOST_INDEX): cv.int_range(min=1, max=50),
                        cv.Optional(CONF_WS_TOKEN): _validate_bridge_token,
                        cv.Optional(CONF_BRIDGE_ID): cv.int_range(min=1, max=0xFFFFFFFF),
                        cv.Optional(CONF_NUKI_ID): cv.int_range(min=1, max=0xFFFFFFFF),
                        cv.Optional(CONF_DEVICE_TYPE, default=4): cv.uint8_t,
                        cv.Optional(CONF_CLOUD_STATUS): text_sensor.text_sensor_schema(
                            entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                            icon="mdi:cloud-sync",
                        ),
                        cv.Optional(CONF_CLOUD_EVENT): event.event_schema(
                            event.Event,
                            entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
                            icon="mdi:bell-ring-outline",
                        ),
                        cv.Optional(CONF_RESET_REGISTRATION_BUTTON): button.button_schema(
                            NukiLockResetBridgeRegistrationButton,
                            entity_category=ENTITY_CATEGORY_CONFIG,
                            icon="mdi:cloud-refresh",
                        ),
                    }
                ),
                _validate_bridge,
                cv.requires_component("network"),
            ),
            cv.Optional(CONF_ON_PAIRING_MODE_ON): automation.validate_automation(
                {
                    cv.GenerateID(CONF_TRIGGER_ID): cv.declare_id(PairingModeOnTrigger),
                }
            ),
            cv.Optional(CONF_ON_PAIRING_MODE_OFF): automation.validate_automation(
                {
                    cv.GenerateID(CONF_TRIGGER_ID): cv.declare_id(PairingModeOffTrigger),
                }
            ),
            cv.Optional(CONF_ON_PAIRED): automation.validate_automation(
                {
                    cv.GenerateID(CONF_TRIGGER_ID): cv.declare_id(PairedTrigger),
                }
            ),
            cv.Optional(CONF_ON_EVENT_LOG): automation.validate_automation(
                {
                    cv.GenerateID(CONF_TRIGGER_ID): cv.declare_id(EventLogReceivedTrigger),
                }
            ),
        }
    ),
    esp32_ble.consume_connection_slots(1, "nuki_lock"),
    _validate_device_name,
)


async def to_code(config):
    # device_name identifies this ESP32 to the lock during pairing and seeds the BLE
    # credential/settings storage keys - passing the YAML id (always unique, whether the
    # user set it or ESPHome generated it) keeps multiple nuki_lock: instances on one device
    # from clobbering each other's pairing credentials/PIN settings in flash.
    var = await lock.new_lock(config, config[CONF_ID].id)
    await cg.register_component(var, config)

    # The embedded NukiLock/NukiBle object (not NukiLockComponent itself) is the
    # esp32_ble_client::BLEClientBase - register *it* with the tracker so it gets a GATTC
    # app_id and parse_device()/gattc_event_handler() actually get called. It is not
    # registered as its own ESPHome Component (no cg.register_component for it): its
    # Component::setup()/loop() are instead called explicitly from NukiLockComponent's own
    # setup()/loop() (see nuki_lock.cpp), since it isn't a standalone user-configured entity.
    esp32_ble.register_bt_logger(BTLoggers.GATT)
    await esp32_ble_tracker.register_client(var.get_nuki_lock(), config)

    # Nuki recommends continuous active scanning with interval == window (40ms) for fast,
    # reliable discovery/connection - see
    # https://developer.nuki.io/t/bluetooth-specification-questions/1109/27. ESPHome's own
    # esp32_ble_tracker default (320ms interval / 30ms window, ~9% duty cycle) is tuned for
    # low-power passive beacon detection instead, which makes connecting to a Nuki lock
    # noticeably slower.
    #
    # An earlier test at interval==window (40ms/40ms) appeared to leave already-paired status
    # updates never arriving, while the 320ms/30ms default worked - but that test ran while
    # parse_device()'s service-UUID-list gate for those same status updates was still broken
    # (since fixed; it made advertisement-based status updates impossible at *any* scan
    # timing). The 40ms/40ms regression was likely that bug, not the timing - back on Nuki's
    # own recommendation pending confirmation.
    #
    # scan_parameters is a single global esp32_ble_tracker setting (not a per-client one), so
    # it's forced here unconditionally - esp32_ble_tracker's own to_code() already ran (it's a
    # dependency), so this plain setter call runs after/overrides it regardless of what the
    # user configured in their own esp32_ble_tracker: block.
    LOGGER.warning(
        "nuki_lock is overriding esp32_ble_tracker's scan_parameters to interval=window=40ms "
        "(Nuki's own recommendation) for faster connections. This applies to ALL BLE scanning "
        "on this device, not just nuki_lock."
    )
    ble_tracker = await cg.get_variable(config[esp32_ble_tracker.CONF_ESP32_BLE_ID])
    cg.add(ble_tracker.set_scan_interval(64))  # 40ms / 0.625ms per tick
    cg.add(ble_tracker.set_scan_window(64))  # 40ms / 0.625ms per tick
    cg.add(ble_tracker.set_scan_active(True))
    cg.add(ble_tracker.set_scan_continuous(True))

    # Component Settings
    if CONF_PAIRING_MODE_TIMEOUT in config:
        cg.add(var.set_pairing_mode_timeout(config[CONF_PAIRING_MODE_TIMEOUT]))

    if CONF_EVENT in config:
        cg.add(var.set_event("esphome." + config[CONF_EVENT]))
        
    if CONF_SECURITY_PIN in config:
        pin_template = await cg.templatable(config[CONF_SECURITY_PIN], [], cg.uint32)
        cg.add(var.set_security_pin_config(pin_template))
        
    if CONF_PAIRING_AS_APP in config:
        pairing_as_app_template = await cg.templatable(config[CONF_PAIRING_AS_APP], [], cg.bool_)
        cg.add(var.set_pairing_as_app(pairing_as_app_template))

    if CONF_QUERY_INTERVAL_CONFIG in config:
        cg.add(var.set_query_interval_config(config[CONF_QUERY_INTERVAL_CONFIG]))

    if CONF_QUERY_INTERVAL_AUTH_DATA in config:
        cg.add(var.set_query_interval_auth_data(config[CONF_QUERY_INTERVAL_AUTH_DATA]))

    if CONF_QUERY_INTERVAL_BATTERY_REPORT in config:
        cg.add(var.set_query_interval_battery_report(config[CONF_QUERY_INTERVAL_BATTERY_REPORT]))

    if CONF_BLE_GENERAL_TIMEOUT in config:
        cg.add(var.set_ble_general_timeout(config[CONF_BLE_GENERAL_TIMEOUT]))

    if CONF_BLE_COMMAND_TIMEOUT in config:
        cg.add(var.set_ble_command_timeout(config[CONF_BLE_COMMAND_TIMEOUT]))

    if CONF_BLE_ACTION_TIMEOUT in config:
        cg.add(var.set_ble_action_timeout(config[CONF_BLE_ACTION_TIMEOUT]))

    if CONF_COMMAND_RETRIES in config:
        cg.add(var.set_command_retries(config[CONF_COMMAND_RETRIES]))

    if CONF_COMMAND_RETRY_DELAY in config:
        cg.add(var.set_command_retry_delay(config[CONF_COMMAND_RETRY_DELAY]))

    if CONF_CONFIG_CACHE_TTL in config:
        cg.add(var.set_config_cache_ttl(config[CONF_CONFIG_CACHE_TTL]))

    debug = config[CONF_DEBUG]
    cg.add(var.set_debug(
        debug[CONF_DEBUG_CONNECT],
        debug[CONF_DEBUG_COMMUNICATION],
        debug[CONF_DEBUG_READABLE_DATA],
        debug[CONF_DEBUG_HEX_DATA],
        debug[CONF_DEBUG_COMMAND],
    ))

    if door_sensor_input_id := config.get(CONF_DOOR_SENSOR_INPUT):
        door_sensor_input = await cg.get_variable(door_sensor_input_id)
        cg.add(var.set_door_sensor_input(door_sensor_input))

    if hybrid_mode := config.get(CONF_HYBRID_MODE):
        cg.add_define("USE_NUKI_LOCK_HYBRID")
        if CONF_HYBRID_TOPIC_PREFIX in hybrid_mode:
            cg.add(var.set_hybrid_topic_prefix(hybrid_mode[CONF_HYBRID_TOPIC_PREFIX].rstrip("/")))
        cg.add(var.set_hybrid_send_actions(hybrid_mode[CONF_HYBRID_SEND_ACTIONS]))
        cg.add(var.set_hybrid_ble_fallback(hybrid_mode[CONF_HYBRID_BLE_FALLBACK]))
        cg.add(var.set_hybrid_fallback_timeout(hybrid_mode[CONF_HYBRID_FALLBACK_TIMEOUT]))
        cg.add(var.set_hybrid_offline_update_interval(hybrid_mode[CONF_HYBRID_OFFLINE_UPDATE_INTERVAL]))
        if hybrid_connected := hybrid_mode.get(CONF_HYBRID_CONNECTED_BINARY_SENSOR):
            sens = await binary_sensor.new_binary_sensor(hybrid_connected)
            cg.add(var.set_hybrid_connected_binary_sensor(sens))

    # Binary Sensor
    if connected := config.get(CONF_CONNECTED_BINARY_SENSOR):
        sens = await binary_sensor.new_binary_sensor(connected)
        cg.add(var.set_connected_binary_sensor(sens))

    if paired := config.get(CONF_PAIRED_BINARY_SENSOR):
        sens = await binary_sensor.new_binary_sensor(paired)
        cg.add(var.set_paired_binary_sensor(sens))

    if battery_critical := config.get(CONF_BATTERY_CRITICAL_BINARY_SENSOR):
        sens = await binary_sensor.new_binary_sensor(battery_critical)
        cg.add(var.set_battery_critical_binary_sensor(sens))

    if battery_charging := config.get(CONF_BATTERY_CHARGING_BINARY_SENSOR):
        sens = await binary_sensor.new_binary_sensor(battery_charging)
        cg.add(var.set_battery_charging_binary_sensor(sens))

    if keypad_battery_critical := config.get(CONF_KEYPAD_BATTERY_CRITICAL_BINARY_SENSOR):
        sens = await binary_sensor.new_binary_sensor(keypad_battery_critical)
        cg.add(var.set_keypad_battery_critical_binary_sensor(sens))

    if door_sensor_battery_critical := config.get(CONF_DOOR_SENSOR_BATTERY_CRITICAL_BINARY_SENSOR):
        sens = await binary_sensor.new_binary_sensor(door_sensor_battery_critical)
        cg.add(var.set_door_sensor_battery_critical_binary_sensor(sens))

    if door_sensor := config.get(CONF_DOOR_SENSOR_BINARY_SENSOR):
        sens = await binary_sensor.new_binary_sensor(door_sensor)
        cg.add(var.set_door_sensor_binary_sensor(sens))

    if remote_access_connected := config.get(CONF_REMOTE_ACCESS_CONNECTED_BINARY_SENSOR):
        sens = await binary_sensor.new_binary_sensor(remote_access_connected)
        cg.add(var.set_remote_access_connected_binary_sensor(sens))

    # Sensor
    if battery_level := config.get(CONF_BATTERY_LEVEL_SENSOR):
        sens = await sensor.new_sensor(battery_level)
        cg.add(var.set_battery_level_sensor(sens))

    if battery_voltage := config.get(CONF_BATTERY_VOLTAGE_SENSOR):
        sens = await sensor.new_sensor(battery_voltage)
        cg.add(var.set_battery_voltage_sensor(sens))

    if battery_drain := config.get(CONF_BATTERY_DRAIN_SENSOR):
        sens = await sensor.new_sensor(battery_drain)
        cg.add(var.set_battery_drain_sensor(sens))

    if motor_current := config.get(CONF_MOTOR_CURRENT_SENSOR):
        sens = await sensor.new_sensor(motor_current)
        cg.add(var.set_motor_current_sensor(sens))

    if bt_signal := config.get(CONF_BT_SIGNAL_SENSOR):
        sens = await sensor.new_sensor(bt_signal)
        cg.add(var.set_bt_signal_sensor(sens))

    if wifi_connection_strength := config.get(CONF_WIFI_CONNECTION_STRENGTH_SENSOR):
        sens = await sensor.new_sensor(wifi_connection_strength)
        cg.add(var.set_wifi_connection_strength_sensor(sens))

    # Text Sensor
    if door_sensor_state := config.get(CONF_DOOR_SENSOR_STATE_TEXT_SENSOR):
        sens = await text_sensor.new_text_sensor(door_sensor_state)
        cg.add(var.set_door_sensor_state_text_sensor(sens))

    if last_unlock_user := config.get(CONF_LAST_UNLOCK_USER_TEXT_SENSOR):
        sens = await text_sensor.new_text_sensor(last_unlock_user)
        cg.add(var.set_last_unlock_user_text_sensor(sens))

    if last_lock_action_trigger := config.get(CONF_LAST_LOCK_ACTION_TRIGGER_TEXT_SENSOR):
        sens = await text_sensor.new_text_sensor(last_lock_action_trigger)
        cg.add(var.set_last_lock_action_trigger_text_sensor(sens))

    if last_lock_action := config.get(CONF_LAST_LOCK_ACTION_TEXT_SENSOR):
        sens = await text_sensor.new_text_sensor(last_lock_action)
        cg.add(var.set_last_lock_action_text_sensor(sens))

    if pin_state := config.get(CONF_PIN_STATE_TEXT_SENSOR):
        sens = await text_sensor.new_text_sensor(pin_state)
        cg.add(var.set_pin_state_text_sensor(sens))

    if wifi_connection_status := config.get(CONF_WIFI_CONNECTION_STATUS_TEXT_SENSOR):
        sens = await text_sensor.new_text_sensor(wifi_connection_status)
        cg.add(var.set_wifi_connection_status_text_sensor(sens))

    if mqtt_connection_status := config.get(CONF_MQTT_CONNECTION_STATUS_TEXT_SENSOR):
        sens = await text_sensor.new_text_sensor(mqtt_connection_status)
        cg.add(var.set_mqtt_connection_status_text_sensor(sens))

    if thread_connection_status := config.get(CONF_THREAD_CONNECTION_STATUS_TEXT_SENSOR):
        sens = await text_sensor.new_text_sensor(thread_connection_status)
        cg.add(var.set_thread_connection_status_text_sensor(sens))

    # Button
    if unpair := config.get(CONF_UNPAIR_BUTTON):
        b = await button.new_button(unpair)
        await cg.register_parented(b, config[CONF_ID])
        cg.add(var.set_unpair_button(b))

    if request_calibration := config.get(CONF_REQUEST_CALIBRATION_BUTTON):
        b = await button.new_button(request_calibration)
        await cg.register_parented(b, config[CONF_ID])
        cg.add(var.set_request_calibration_button(b))

    # Number
    if led_brightness := config.get(CONF_LED_BRIGHTNESS_NUMBER):
        n = await number.new_number(
            led_brightness, min_value=0, max_value=5, step=1
        )
        await cg.register_parented(n, config[CONF_ID])
        cg.add(var.set_led_brightness_number(n))

    if timezone_offset := config.get(CONF_TIMEZONE_OFFSET_NUMBER):
        n = await number.new_number(
            timezone_offset, min_value=-60, max_value=60, step=1
        )
        await cg.register_parented(n, config[CONF_ID])
        cg.add(var.set_timezone_offset_number(n))

    if lock_n_go_timeout := config.get(CONF_LOCK_N_GO_TIMEOUT_NUMBER):
        n = await number.new_number(
            lock_n_go_timeout, min_value=5, max_value=60, step=1
        )
        await cg.register_parented(n, config[CONF_ID])
        cg.add(var.set_lock_n_go_timeout_number(n))

    if auto_lock_timeout := config.get(CONF_AUTO_LOCK_TIMEOUT_NUMBER):
        n = await number.new_number(
            auto_lock_timeout, min_value=5, max_value=60, step=1
        )
        await cg.register_parented(n, config[CONF_ID])
        cg.add(var.set_auto_lock_timeout_number(n))

    if unlatch_duration := config.get(CONF_UNLATCH_DURATION_NUMBER):
        n = await number.new_number(
            unlatch_duration, min_value=5, max_value=60, step=1
        )
        await cg.register_parented(n, config[CONF_ID])
        cg.add(var.set_unlatch_duration_number(n))

    if unlocked_position_offset := config.get(CONF_UNLOCKED_POSITION_OFFSET_NUMBER):
        n = await number.new_number(
            unlocked_position_offset, min_value=-90, max_value=180, step=1
        )
        await cg.register_parented(n, config[CONF_ID])
        cg.add(var.set_unlocked_position_offset_number(n))

    if locked_position_offset := config.get(CONF_LOCKED_POSITION_OFFSET_NUMBER):
        n = await number.new_number(
            locked_position_offset, min_value=-180, max_value=90, step=1
        )
        await cg.register_parented(n, config[CONF_ID])
        cg.add(var.set_locked_position_offset_number(n))

    if single_locked_position_offset := config.get(CONF_SINGLE_LOCKED_POSITION_OFFSET_NUMBER):
        n = await number.new_number(
            single_locked_position_offset, min_value=-180, max_value=180, step=1
        )
        await cg.register_parented(n, config[CONF_ID])
        cg.add(var.set_single_locked_position_offset_number(n))

    if unlocked_to_locked_transition_offset := config.get(CONF_UNLOCKED_TO_LOCKED_TRANSITION_OFFSET_NUMBER):
        n = await number.new_number(
            unlocked_to_locked_transition_offset, min_value=-180, max_value=180, step=1
        )
        await cg.register_parented(n, config[CONF_ID])
        cg.add(var.set_unlocked_to_locked_transition_offset_number(n))

    # Switch
    if pairing_mode := config.get(CONF_PAIRING_MODE_SWITCH):
        s = await switch.new_switch(pairing_mode)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_pairing_mode_switch(s))

    if bluetooth_pairing_enabled := config.get(CONF_BLUETOOTH_PAIRING_ENABLED_SWITCH):
        s = await switch.new_switch(bluetooth_pairing_enabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_bluetooth_pairing_enabled_switch(s))

    if button_enabled := config.get(CONF_BUTTON_ENABLED_SWITCH):
        s = await switch.new_switch(button_enabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_button_enabled_switch(s))

    if auto_unlatch := config.get(CONF_AUTO_UNLATCH_SWITCH):
        s = await switch.new_switch(auto_unlatch)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_auto_unlatch_enabled_switch(s))

    if led_enabled := config.get(CONF_LED_ENABLED_SWITCH):
        s = await switch.new_switch(led_enabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_led_enabled_switch(s))

    if nightmode_enabled := config.get(CONF_NIGHT_MODE_ENABLED_SWITCH):
        s = await switch.new_switch(nightmode_enabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_nightmode_enabled_switch(s))

    if night_mode_auto_lock_enabled := config.get(CONF_NIGHT_MODE_AUTO_LOCK_ENABLED_SWITCH):
        s = await switch.new_switch(night_mode_auto_lock_enabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_night_mode_auto_lock_enabled_switch(s))

    if night_mode_auto_unlock_disabled := config.get(CONF_NIGHT_MODE_AUTO_UNLOCK_DISABLED_SWITCH):
        s = await switch.new_switch(night_mode_auto_unlock_disabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_night_mode_auto_unlock_disabled_switch(s))

    if night_mode_immediate_lock_on_start := config.get(CONF_NIGHT_MODE_IMMEDIATE_LOCK_ON_START_ENABLED_SWITCH):
        s = await switch.new_switch(night_mode_immediate_lock_on_start)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_night_mode_immediate_lock_on_start_switch(s))

    if auto_lock_enabled := config.get(CONF_AUTO_LOCK_ENABLED_SWITCH):
        s = await switch.new_switch(auto_lock_enabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_auto_lock_enabled_switch(s))

    if auto_unlock_disabled := config.get(CONF_AUTO_UNLOCK_DISABLED_SWITCH):
        s = await switch.new_switch(auto_unlock_disabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_auto_unlock_disabled_switch(s))

    if immediate_auto_lock_enabled := config.get(CONF_IMMEDIATE_AUTO_LOCK_ENABLED_SWITCH):
        s = await switch.new_switch(immediate_auto_lock_enabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_immediate_auto_lock_enabled_switch(s))

    if auto_update_enabled := config.get(CONF_AUTO_UPDATE_ENABLED_SWITCH):
        s = await switch.new_switch(auto_update_enabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_auto_update_enabled_switch(s))

    if single_lock_enabled := config.get(CONF_SINGLE_LOCK_ENABLED_SWITCH):
        s = await switch.new_switch(single_lock_enabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_single_lock_enabled_switch(s))

    if dst_mode := config.get(CONF_DST_MODE_ENABLED_SWITCH):
        s = await switch.new_switch(dst_mode)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_dst_mode_enabled_switch(s))

    if auto_battery_type_detection := config.get(CONF_AUTO_BATTERY_TYPE_DETECTION_ENABLED_SWITCH):
        s = await switch.new_switch(auto_battery_type_detection)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_auto_battery_type_detection_enabled_switch(s))

    if slow_speed_during_night_mode := config.get(CONF_SLOW_SPEED_DURING_NIGHT_MODE_ENABLED_SWITCH):
        s = await switch.new_switch(slow_speed_during_night_mode)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_slow_speed_during_night_mode_enabled_switch(s))

    if detached_cylinder := config.get(CONF_DETACHED_CYLINDER_ENABLED_SWITCH):
        s = await switch.new_switch(detached_cylinder)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_detached_cylinder_enabled_switch(s))

    if logging_enabled := config.get(CONF_LOGGING_ENABLED_SWITCH):
        s = await switch.new_switch(logging_enabled)
        await cg.register_parented(s, config[CONF_ID])
        cg.add(var.set_logging_enabled_switch(s))

    # Select
    if single_button_press_action := config.get(CONF_SINGLE_BUTTON_PRESS_ACTION_SELECT):
        sel = await select.new_select(
            single_button_press_action,
            options=CONF_BUTTON_PRESS_ACTION_SELECT_OPTIONS,
        )
        await cg.register_parented(sel, config[CONF_ID])
        cg.add(var.set_single_button_press_action_select(sel))

    if double_button_press_action := config.get(CONF_DOUBLE_BUTTON_PRESS_ACTION_SELECT):
        sel = await select.new_select(
            double_button_press_action,
            options=CONF_BUTTON_PRESS_ACTION_SELECT_OPTIONS,
        )
        await cg.register_parented(sel, config[CONF_ID])
        cg.add(var.set_double_button_press_action_select(sel))

    if fob_action_1 := config.get(CONF_FOB_ACTION_1_SELECT):
        sel = await select.new_select(
            fob_action_1,
            options=CONF_FOB_ACTION_SELECT_OPTIONS,
        )
        await cg.register_parented(sel, config[CONF_ID])
        cg.add(var.set_fob_action_1_select(sel))

    if fob_action_2 := config.get(CONF_FOB_ACTION_2_SELECT):
        sel = await select.new_select(
            fob_action_2,
            options=CONF_FOB_ACTION_SELECT_OPTIONS,
        )
        await cg.register_parented(sel, config[CONF_ID])
        cg.add(var.set_fob_action_2_select(sel))

    if fob_action_3 := config.get(CONF_FOB_ACTION_3_SELECT):
        sel = await select.new_select(
            fob_action_3,
            options=CONF_FOB_ACTION_SELECT_OPTIONS,
        )
        await cg.register_parented(sel, config[CONF_ID])
        cg.add(var.set_fob_action_3_select(sel))

    if timezone := config.get(CONF_TIMEZONE_SELECT):
        sel = await select.new_select(
            timezone,
            options=CONF_TIMEZONE_SELECT_OPTIONS,
        )
        await cg.register_parented(sel, config[CONF_ID])
        cg.add(var.set_timezone_select(sel))

    if advertising_mode := config.get(CONF_ADVERTISING_MODE_SELECT):
        sel = await select.new_select(
            advertising_mode,
            options=CONF_ADVERTISING_MODE_SELECT_OPTIONS,
        )
        await cg.register_parented(sel, config[CONF_ID])
        cg.add(var.set_advertising_mode_select(sel))

    if battery_type := config.get(CONF_BATTERY_TYPE_SELECT):
        sel = await select.new_select(
            battery_type,
            options=CONF_BATTERY_TYPE_SELECT_OPTIONS,
        )
        await cg.register_parented(sel, config[CONF_ID])
        cg.add(var.set_battery_type_select(sel))

    if motor_speed := config.get(CONF_MOTOR_SPEED_SELECT):
        sel = await select.new_select(
            motor_speed,
            options=CONF_MOTOR_SPEED_SELECT_OPTIONS,
        )
        await cg.register_parented(sel, config[CONF_ID])
        cg.add(var.set_motor_speed_select(sel))

    # Callback
    for conf in config.get(CONF_ON_PAIRING_MODE_ON, []):
        trigger = cg.new_Pvariable(conf[CONF_TRIGGER_ID], var)
        await automation.build_automation(trigger, [], conf)

    for conf in config.get(CONF_ON_PAIRING_MODE_OFF, []):
        trigger = cg.new_Pvariable(conf[CONF_TRIGGER_ID], var)
        await automation.build_automation(trigger, [], conf)

    for conf in config.get(CONF_ON_PAIRED, []):
        trigger = cg.new_Pvariable(conf[CONF_TRIGGER_ID], var)
        await automation.build_automation(trigger, [], conf)

    for conf in config.get(CONF_ON_EVENT_LOG, []):
        trigger = cg.new_Pvariable(conf[CONF_TRIGGER_ID], var)
        await automation.build_automation(trigger, [(LogEntry, "x")], conf)

    # Bridge
    if bridge_conf := config.get(CONF_BRIDGE):
        cg.add_define("USE_NUKI_LOCK_BRIDGE")
        add_idf_component(
            name="espressif/esp_websocket_client",
            ref="^1.2.0",
        )
        # The bridge's websocket runs over esp-tls, which ESPHome compiles out unless asked for
        request_tls()
        require_full_certificate_bundle()

        bridge_var = cg.new_Pvariable(
            bridge_conf[CONF_ID],
            var,
            f"{config[CONF_ID].id[:5]}_br",
        )
        if ws_token := bridge_conf.get(CONF_WS_TOKEN):
            cg.add(bridge_var.set_ws_token(ws_token))
            cg.add(bridge_var.set_host_index(bridge_conf[CONF_HOST_INDEX]))
        if bridge_id := bridge_conf.get(CONF_BRIDGE_ID):
            cg.add(bridge_var.set_bridge_id(bridge_id))
        if nuki_id := bridge_conf.get(CONF_NUKI_ID):
            cg.add(bridge_var.set_nuki_id(nuki_id))
        cg.add(bridge_var.set_device_type(bridge_conf[CONF_DEVICE_TYPE]))
        if cloud_status := bridge_conf.get(CONF_CLOUD_STATUS):
            sens = await text_sensor.new_text_sensor(cloud_status)
            cg.add(bridge_var.set_cloud_status_sensor(sens))
        if cloud_event := bridge_conf.get(CONF_CLOUD_EVENT):
            ev = await event.new_event(
                cloud_event,
                event_types=[
                    "connected",
                    "disconnected",
                    "bridge_id_received",
                    "keyturner_request",
                    "keyturner_response",
                    "keyturner_event",
                    "error",
                ],
            )
            cg.add(bridge_var.set_cloud_event(ev))
        if reset_registration := bridge_conf.get(CONF_RESET_REGISTRATION_BUTTON):
            b = await button.new_button(reset_registration)
            await cg.register_parented(b, config[CONF_ID])
        cg.add(var.set_bridge(bridge_var))

    # Libraries
    if arduino_bundles_libsodium():
        # arduino-esp32 (below IDF 6.0) ships espressif/libsodium, and ESPHome's
        # noise component then falls back to its PlatformIO libsodium library.
        # Ignore that one so espressif's full libsodium is the only copy;
        # noise-c links against it via the shared managed-components requirement.
        cg.add_platformio_option("lib_ignore", ["libsodium"])
        add_idf_component(
            name="espressif/libsodium",
            ref="^1.0.20~2",
        )
        # libsodium's HMAC-SHA256 can return wrong results when backed by hardware SHA
        # acceleration via mbedTLS (likely related to esphome/esphome#12707, #13021, #13234).
        # Force libsodium to use its own SHA implementation instead.
        add_idf_sdkconfig_option("CONFIG_LIBSODIUM_USE_MBEDTLS_SHA", False)
    else:
        # Everywhere else ESPHome's noise component (`api` encryption) adds its own
        # esphome/libsodium as an ESP-IDF managed component, which can't coexist with
        # espressif/libsodium. Always use ESPHome's port (same version as noise, so
        # both requests dedupe) and compile the modules it leaves out in nuki_sodium.
        add_idf_component(
            name="esphome/libsodium",
            ref=LIBSODIUM_VERSION,
        )
        add_idf_component(
            name="nuki_sodium",
            path=str(NUKI_SODIUM_DIR),
        )

    # NukiBleEsp32 (lock-only subset, Opener files excluded) is vendored directly as
    # component sources instead of a fetched IDF component, see nuki_ble.cpp/.h,
    # nuki_lock_protocol.cpp/.h etc. in this directory. It now talks to the lock via
    # ESPHome's own (Bluedroid-based) BLE stack (esp32_ble_tracker/esp32_ble_client)
    # instead of NimBLE.

    # Nuki relies on seeing every advertisement to catch lock-state-changed notifications
    # (a status bit inside the manufacturer data - see NukiBle::parse_device()), so
    # duplicate-advertisement filtering must stay off.
    add_idf_sdkconfig_option("CONFIG_BTDM_BLE_SCAN_DUPL", False)

    # Keep the lock's GATT services cached in NVS (like bluetooth_proxy's cache_services).
    # Without it, ESPHome clears Bluedroid's cache after every disconnect and each
    # connection runs a full service discovery (~5 s with Nuki locks) before a command
    # can be sent. A cache that no longer fits the lock is dropped by NukiBle.
    add_idf_sdkconfig_option("CONFIG_BT_GATTC_CACHE_NVS_FLASH", True)

    # Build flags
    cg.add_build_flag("-Wno-unused-result")
    cg.add_build_flag("-Wno-ignored-qualifiers")
    cg.add_build_flag("-Wno-missing-field-initializers")
    cg.add_build_flag("-Wno-maybe-uninitialized")


def _final_validate(config):
    full_config = fv.full_config.get()

    if CORE.is_esp32:
        # Check API configuration
        if "api" in full_config:
            api_conf = full_config.get("api", {})
            if api_conf.get("encryption"):
                LOGGER.warning("Consider disabling API encryption to successfully pair with the Nuki Smart Lock (it consumes quite a bit of memory and might lead to crashes).")
            
            if not api_conf.get("custom_services", False):
                LOGGER.warning("Enable custom_services to use API services like 'lock_n_go', 'add_keypad_entry', etc.")

            if not api_conf.get("homeassistant_services", False):
                LOGGER.warning("Enable homeassistant_services to use nuki event logs.")

        if CONF_BRIDGE in config and config.get(CONF_PAIRING_AS_APP) is True:
            LOGGER.warning("bridge needs pairing_as_app: false, the Nuki cloud only knows a lock that is paired as a bridge (re-pair the lock after changing it).")

        if CONF_HYBRID_MODE in config:
            if config.get(CONF_PAIRING_AS_APP) is False:
                LOGGER.warning("hybrid_mode needs pairing_as_app: true (re-pair the lock after changing it).")
            if full_config.get("mqtt", {}).get("discovery", True) is not False and "api" in full_config:
                LOGGER.warning("hybrid_mode: consider 'discovery: false' in mqtt: to not announce all entities over MQTT as well.")

    return config

FINAL_VALIDATE_SCHEMA = _final_validate


# Actions
NUKI_LOCK_ACTION_SCHEMA = automation.maybe_simple_id(
    {
        cv.GenerateID(): cv.use_id(NukiLockComponent)
    }
)

@automation.register_action(
    "nuki_lock.unpair",
    NukiLockUnpairAction,
    NUKI_LOCK_ACTION_SCHEMA,
    synchronous=True
)
async def nuki_lock_unpair_to_code(config, action_id, template_arg, args):
    var = cg.new_Pvariable(action_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    return var


@automation.register_action(
    "nuki_lock.request_calibration",
    NukiLockRequestCalibrationAction,
    NUKI_LOCK_ACTION_SCHEMA,
    synchronous=True
)
async def nuki_lock_request_calibration_to_code(config, action_id, template_arg, args):
    var = cg.new_Pvariable(action_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    return var


NUKI_LOCK_SET_PAIRING_MODE_SCHEMA = automation.maybe_simple_id(
    {
        cv.GenerateID(): cv.use_id(NukiLockComponent),
        cv.Required(CONF_PAIRING_MODE_SWITCH): cv.templatable(cv.boolean)
    }
)

@automation.register_action(
    "nuki_lock.set_pairing_mode",
    NukiLockPairingModeAction,
    NUKI_LOCK_SET_PAIRING_MODE_SCHEMA,
    synchronous=True
)
async def nuki_lock_set_pairing_mode_to_code(config, action_id, template_arg, args):
    var = cg.new_Pvariable(action_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    pairing_mode_template_ = await cg.templatable(config[CONF_PAIRING_MODE_SWITCH], args, cg.bool_)
    cg.add(var.set_pairing_mode(pairing_mode_template_))
    return var


NUKI_LOCK_SET_SECURITY_PIN_SCHEMA = automation.maybe_simple_id(
    {
        cv.GenerateID(): cv.use_id(NukiLockComponent),
        cv.Required(CONF_SECURITY_PIN): cv.templatable(cv.uint32_t),
    }
)

@automation.register_action(
    "nuki_lock.set_security_pin",
    NukiLockSecurityPinAction,
    NUKI_LOCK_SET_SECURITY_PIN_SCHEMA,
    synchronous=True
)
async def nuki_lock_set_security_pin_to_code(config, action_id, template_arg, args):
    var = cg.new_Pvariable(action_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    pin_template_ = await cg.templatable(config[CONF_SECURITY_PIN], args, cg.uint32)
    cg.add(var.set_new_pin(pin_template_))
    return var


NUKI_LOCK_CONDITION_SCHEMA = cv.Schema({cv.GenerateID(): cv.use_id(NukiLockComponent)})

@automation.register_condition("nuki_lock.connected", NukiLockConnectedCondition, NUKI_LOCK_CONDITION_SCHEMA)
async def nuki_lock_connected_to_code(config, condition_id, template_arg, args):
    var = cg.new_Pvariable(condition_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    return var

@automation.register_condition("nuki_lock.paired", NukiLockPairedCondition, NUKI_LOCK_CONDITION_SCHEMA)
async def nuki_lock_paired_to_code(config, condition_id, template_arg, args):
    var = cg.new_Pvariable(condition_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    return var