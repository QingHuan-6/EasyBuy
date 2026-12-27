from app.core.settings import cfg


def setting(name, default):
    raw = cfg.get("retrieval." + name, {}).get("config_value")
    try:
        return type(default)(raw)
    except (TypeError, ValueError):
        return default
