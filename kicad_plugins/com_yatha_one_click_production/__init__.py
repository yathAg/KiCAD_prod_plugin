try:
    from .plugin import OneClickProductionPlugin

    plugin = OneClickProductionPlugin()
    plugin.register()
except Exception:
    import logging

    logging.getLogger(__name__).exception("Failed to register One Click Production plugin")
