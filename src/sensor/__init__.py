from .manager import get_manager


def auto_discover_and_start():
    print("[Info][Sensor] Parsing config and starting sensors...")
    get_manager().load_and_start_all()


__all__ = ["auto_discover_and_start"]
