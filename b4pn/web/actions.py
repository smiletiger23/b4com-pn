"""Команды приложения, не требующие HTTP-соединения."""
from b4pn import parsing as pn
from b4pn.storage import records
from b4pn.web import decoders
from b4pn.catalog import consolidation
from b4pn.web import workspace
from b4pn.knowledge import features
from b4pn.catalog import reparse
from b4pn.catalog.catalog import search_page
from b4pn.storage.data_paths import sibling
from b4pn.components import FIELDS
from b4pn.comparison import settings, weights
from b4pn.knowledge.mappings import manage


def process(data, path):
    query = data.get("query", "").strip()
    if len(query) > 600:
        raise ValueError("Слишком длинный запрос")
    action = data.get("action", "search")
    if action == "decoders":
        return decoders.process(path, data)
    if action in ("virtual_groups","set_target","duplicate_exclusions","exclude_duplicate","restore_duplicate"):
        return consolidation.manage(path,data)
    if action in ("list_mappings", "create_mapping", "edit_mapping", "delete_mapping"):
        return manage(data, path)
    if action in ("interface", "backup", "backups", "restore", "export_db", "export_memory",
                  "export_settings", "import_memory", "import_settings"):
        return workspace.transfer(path, data)
    if action in ("edit_info","correct","corrections","dictionary","history","analytics","prefer","inspect"):
        return features.manage(path,data)
    if action == "preferences":
        policy_file = sibling(path, "preference_policy.json")
        policy = features.preference_policy(data.get("preference_policy", records.read(policy_file) or {}))
        if "weights" in data:
            weights(path, data["weights"], validate_only=True)
        rules, minimum = settings(path, data.get("ignored"), data.get("minimum"))
        if "preference_policy" in data:
            from b4pn.storage.integrity import save_json
            save_json(policy_file, policy)
        return {"preference_policy": policy, "defaultWeights": weights(path, {}, True), "weights": weights(path, data.get("weights")), "fields": FIELDS, "labels": pn.LABEL, "ignored": rules,
                "minimum": minimum, "defaultMinimum": pn.DEFAULT_SIMILARITY}
    if action == "diagnostics":
        return reparse.diagnostics(path, data.get("group", "errors"), query, int(data.get("page", 0)))
    if action == "preview_parse":
        return reparse.plan(path)[1]
    if action == "apply_parse":
        return reparse.apply(path, data["token"], data["codes"])
    if action != "search":
        raise ValueError("Добавление компонентов доступно только через импорт XLSX.")

    return search_page(data, path, query)
