"""One module per group of routes.

Each exposes ``register(app, ctx)``: it defines its handlers and attaches
them, taking everything it shares with the rest of the site from the
``AppContext`` (web/context.py). The handler bodies are the ones that lived
in ``create_app`` when it was an 8,000-line closure, moved unchanged. Two
routers publish a helper on the context for a later one (geo's
movement_network, entry's random_readable_entry); create_app registers them
in that order.
"""
