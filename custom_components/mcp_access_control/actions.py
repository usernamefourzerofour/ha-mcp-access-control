"""Actions of any integration that an administrator lets a user's AI run by name.

The areas already cover the most common actions. This is for the rest, one at a time.
The action runs as the user, so its integration can still refuse it.
"""

from typing import Any

from homeassistant.core import HomeAssistant, SupportsResponse, callback, split_entity_id
from homeassistant.helpers.service import async_get_all_descriptions
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util.json import JsonObjectType

from .areas import AREA_DOMAINS

# These change the setup, or reach things in every area no matter what is hidden.
_NEVER_DOMAINS = frozenset(
    {
        "assist_satellite",
        "backup",
        "cloud",
        "conversation",
        "frontend",
        "group",
        "hassio",
        "homeassistant",
        "logger",
        "lovelace",
        "recorder",
        "system_log",
        "update",
    }
)


def can_be_chosen(action: str) -> bool:
    """Return True if an administrator may give access to the action by name."""
    domain, _, service = action.partition(".")
    return (
        bool(service)
        and domain not in _NEVER_DOMAINS
        and domain not in AREA_DOMAINS
        and service != "reload"
        and not service.startswith("reload_")
    )


@callback
def only_returns_data(hass: HomeAssistant, action: str) -> bool:
    """Return True if the action says that it only looks something up."""
    return hass.services.supports_response(*split_entity_id(action)) is SupportsResponse.ONLY


async def async_describe(
    hass: HomeAssistant, wanted: frozenset[str] | None = None
) -> list[JsonObjectType]:
    """Return the actions that exist and can be chosen, sorted by name."""
    descriptions = await async_get_all_descriptions(hass)
    found = {
        action: description
        for domain, services in descriptions.items()
        for service, description in services.items()
        if can_be_chosen(action := f"{domain}.{service}") and (wanted is None or action in wanted)
    }
    domains = {split_entity_id(action)[0] for action in found}
    texts = await async_get_translations(hass, "en", "services", domains)
    result: list[JsonObjectType] = []
    for action, description in sorted(found.items()):
        domain, service = split_entity_id(action)
        if not hass.services.has_service(domain, service):
            continue
        prefix = f"component.{domain}.services.{service}"

        def text(path: str, source: dict[str, Any], prefix: str = prefix) -> str:
            key = path.rpartition(".")[2]
            return str(texts.get(f"{prefix}.{path}") or source.get(key) or "")

        fields: JsonObjectType = {}
        if "target" in description:
            fields["entity_id"] = {"description": "Entity IDs to act on."}
        for name, field in _flat_fields(description.get("fields") or {}):
            fields[name] = {
                "description": text(f"fields.{name}.description", field)
                or text(f"fields.{name}.name", field),
                "required": bool(field.get("required", False)),
            }
            if (example := field.get("example")) is not None:
                fields[name]["example"] = str(example)
        result.append(
            {
                "action": action,
                "name": text("name", description) or action,
                "description": text("description", description),
                "fields": fields,
                "only_returns_data": only_returns_data(hass, action),
            }
        )
    return result


def _flat_fields(fields: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Return the fields, also those that are grouped in a section."""
    result: list[tuple[str, dict[str, Any]]] = []
    for name, field in fields.items():
        if isinstance(field, dict) and isinstance(field.get("fields"), dict):
            result.extend(_flat_fields(field["fields"]))
        else:
            result.append((name, field or {}))
    return result
