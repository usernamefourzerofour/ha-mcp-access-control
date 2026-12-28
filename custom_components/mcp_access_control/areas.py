"""The areas that access is set for, and what each of them contains.

This file is the whole list of what an area gives. Actions that are not listed here
cannot be run, unless an administrator chose them by name (see actions.py), so nothing
new is included when Home Assistant adds an action.
"""

from homeassistant.components.cover import CoverDeviceClass
from homeassistant.core import HomeAssistant, split_entity_id
from homeassistant.helpers import entity_registry as er

LISTS = "lists"
CALENDARS = "calendars"
DEVICES = "devices"
MEDIA = "media"
SECURITY = "security"
AUTOMATIONS = "automations"
HELPERS = "helpers"
OTHER = "other"
SYSTEM = "system"

AREAS = (LISTS, CALENDARS, DEVICES, MEDIA, SECURITY, AUTOMATIONS, HELPERS, OTHER, SYSTEM)
READ_ONLY_AREAS = frozenset({OTHER, SYSTEM})

_DOMAINS = {
    "todo": LISTS,
    "calendar": CALENDARS,
    "light": DEVICES,
    "switch": DEVICES,
    "climate": DEVICES,
    "water_heater": DEVICES,
    "fan": DEVICES,
    "humidifier": DEVICES,
    "vacuum": DEVICES,
    "lawn_mower": DEVICES,
    "media_player": MEDIA,
    "lock": SECURITY,
    "alarm_control_panel": SECURITY,
    "valve": SECURITY,
    "siren": SECURITY,
    "automation": AUTOMATIONS,
    "script": AUTOMATIONS,
    "scene": AUTOMATIONS,
}

# Actions of these belong to an area and cannot be chosen one by one.
AREA_DOMAINS = frozenset({*_DOMAINS, "cover"})

# The helpers that Home Assistant saves in one common way, see helpers.py. Their actions can
# also be chosen one by one, for a user who may only read helpers.
HELPER_DOMAINS = (
    "input_boolean",
    "input_button",
    "input_datetime",
    "input_number",
    "input_select",
    "input_text",
    "counter",
    "schedule",
    "timer",
)
_DOMAINS.update(dict.fromkeys(HELPER_DOMAINS, HELPERS))

# A cover only counts as a device if it says that it covers a window. Any other cover,
# also one that does not say what it is, may be a way into the house.
_HARMLESS_COVERS = frozenset(
    {
        CoverDeviceClass.AWNING,
        CoverDeviceClass.BLIND,
        CoverDeviceClass.CURTAIN,
        CoverDeviceClass.SHADE,
        CoverDeviceClass.SHUTTER,
    }
)

_COVER_ACTIONS = {
    "cover.open_cover": (),
    "cover.close_cover": (),
    "cover.stop_cover": (),
    "cover.set_cover_position": ("position",),
    "cover.open_cover_tilt": (),
    "cover.close_cover_tilt": (),
    "cover.stop_cover_tilt": (),
    "cover.set_cover_tilt_position": ("tilt_position",),
}

# The actions of each area, with the fields that may be given.
ACTIONS: dict[str, dict[str, tuple[str, ...]]] = {
    DEVICES: {
        "light.turn_on": (
            "brightness_pct",
            "brightness_step_pct",
            "color_name",
            "color_temp_kelvin",
            "effect",
            "rgb_color",
            "transition",
        ),
        "light.turn_off": ("transition",),
        "switch.turn_on": (),
        "switch.turn_off": (),
        "climate.turn_on": (),
        "climate.turn_off": (),
        "climate.set_temperature": (
            "temperature",
            "target_temp_high",
            "target_temp_low",
            "hvac_mode",
        ),
        "climate.set_hvac_mode": ("hvac_mode",),
        "climate.set_preset_mode": ("preset_mode",),
        "climate.set_fan_mode": ("fan_mode",),
        "climate.set_humidity": ("humidity",),
        "climate.set_swing_mode": ("swing_mode",),
        "water_heater.turn_on": (),
        "water_heater.turn_off": (),
        "water_heater.set_temperature": ("temperature", "operation_mode"),
        "water_heater.set_operation_mode": ("operation_mode",),
        "fan.turn_on": ("percentage", "preset_mode"),
        "fan.turn_off": (),
        "fan.set_percentage": ("percentage",),
        "fan.set_preset_mode": ("preset_mode",),
        "fan.oscillate": ("oscillating",),
        "humidifier.turn_on": (),
        "humidifier.turn_off": (),
        "humidifier.set_humidity": ("humidity",),
        "humidifier.set_mode": ("mode",),
        "vacuum.start": (),
        "vacuum.pause": (),
        "vacuum.stop": (),
        "vacuum.return_to_base": (),
        "lawn_mower.start_mowing": (),
        "lawn_mower.pause": (),
        "lawn_mower.dock": (),
        **_COVER_ACTIONS,
    },
    MEDIA: {
        "media_player.turn_on": (),
        "media_player.turn_off": (),
        "media_player.media_play": (),
        "media_player.media_pause": (),
        "media_player.media_stop": (),
        "media_player.media_next_track": (),
        "media_player.media_previous_track": (),
        "media_player.media_seek": ("seek_position",),
        "media_player.volume_set": ("volume_level",),
        "media_player.volume_up": (),
        "media_player.volume_down": (),
        "media_player.volume_mute": ("is_volume_muted",),
        "media_player.play_media": ("media_content_id", "media_content_type", "enqueue"),
        "media_player.select_source": ("source",),
        "media_player.select_sound_mode": ("sound_mode",),
        "media_player.shuffle_set": ("shuffle",),
        "media_player.repeat_set": ("repeat",),
        "media_player.join": ("group_members",),
        "media_player.unjoin": (),
    },
    SECURITY: {
        "lock.lock": ("code",),
        "lock.unlock": ("code",),
        "lock.open": ("code",),
        "alarm_control_panel.alarm_arm_home": ("code",),
        "alarm_control_panel.alarm_arm_away": ("code",),
        "alarm_control_panel.alarm_arm_night": ("code",),
        "alarm_control_panel.alarm_arm_vacation": ("code",),
        "alarm_control_panel.alarm_disarm": ("code",),
        "valve.open_valve": (),
        "valve.close_valve": (),
        "valve.stop_valve": (),
        "valve.set_valve_position": ("position",),
        "siren.turn_on": ("duration", "tone", "volume_level"),
        "siren.turn_off": (),
        **_COVER_ACTIONS,
    },
    AUTOMATIONS: {
        "automation.trigger": ("skip_condition",),
        "script.turn_on": ("variables",),
        "script.turn_off": (),
        "scene.turn_on": ("transition",),
    },
    HELPERS: {
        "input_boolean.turn_on": (),
        "input_boolean.turn_off": (),
        "input_boolean.toggle": (),
        "input_button.press": (),
        "input_datetime.set_datetime": ("date", "time", "datetime", "timestamp"),
        "input_number.set_value": ("value",),
        "input_number.increment": (),
        "input_number.decrement": (),
        "input_select.select_option": ("option",),
        "input_select.select_next": ("cycle",),
        "input_select.select_previous": ("cycle",),
        "input_text.set_value": ("value",),
        "counter.increment": (),
        "counter.decrement": (),
        "counter.reset": (),
        "counter.set_value": ("value",),
        "timer.start": ("duration",),
        "timer.pause": (),
        "timer.cancel": (),
        "timer.finish": (),
    },
}

# Fields that name more entities. These must be in the area as well.
ENTITY_FIELDS = ("group_members",)

# Home Assistant's own tools that only read, and the area that gives access to them.
CORE_TOOLS: dict[str, str] = {
    "automation__get_config": AUTOMATIONS,
    "automation__list_automations": AUTOMATIONS,
    "blueprint__get_blueprint": AUTOMATIONS,
    "blueprint__list_blueprints": AUTOMATIONS,
    "scene__get_config": AUTOMATIONS,
    "scene__list_scenes": AUTOMATIONS,
    "script__get_config": AUTOMATIONS,
    "script__list_scripts": AUTOMATIONS,
    "trace__get_trace": AUTOMATIONS,
    "trace__list_traces": AUTOMATIONS,
    "config__get_area_settings": SYSTEM,
    "config__get_config_entries": SYSTEM,
    "config__get_core_config": SYSTEM,
    "config__get_device_settings": SYSTEM,
    "config__get_entity_settings": SYSTEM,
    "config__get_floor_settings": SYSTEM,
    "config__get_flows_in_progress": SYSTEM,
    "config__get_label_settings": SYSTEM,
    "energy__get_preferences": SYSTEM,
    "hassio__get_apps": SYSTEM,
    "hassio__get_logs": SYSTEM,
    "history__get_history": SYSTEM,
    "history__search_statistics": SYSTEM,
    "repairs__get_issues": SYSTEM,
    "system_health__get_system_info": SYSTEM,
    "system_log__get_entries": SYSTEM,
    "system_log__get_logs": SYSTEM,
}

# These can look at everything at once, so they need access to read every area.
CORE_TOOLS_FOR_EVERYTHING = frozenset({"homeassistant__render_template", "search__search"})


def area_of(hass: HomeAssistant, entity_id: str) -> str:
    """Return the area that an entity belongs to."""
    domain = split_entity_id(entity_id)[0]
    entry = er.async_get(hass).async_get(entity_id)
    # Such as the switch for an option of a device. That is setup, not a plug.
    if entry and entry.entity_category and _DOMAINS.get(domain) not in (AUTOMATIONS, HELPERS):
        return OTHER if _DOMAINS.get(domain) != SECURITY else SECURITY
    if domain == "cover":
        state = hass.states.get(entity_id)
        device_class = state.attributes.get("device_class") if state else None
        return DEVICES if device_class in _HARMLESS_COVERS else SECURITY
    return _DOMAINS.get(domain, OTHER)
