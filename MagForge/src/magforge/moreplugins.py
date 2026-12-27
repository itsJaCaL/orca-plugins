"""The More plugins list: opens one of JaCaL's other plugins in the web browser."""
# ==== 3D RoyaL Lab more plugins: start (made by _shared/apply_more_plugins.py; edit it there) ====
RL_MORE_URL = "https://cloud.orcaslicer.com/app/plugins/shared-plugins/"
RL_MORE_IDS = (
    "56485060-8704-482c-bc19-b7a6ab3368df",
    "58125aac-0db4-4f11-891a-692891cb2708",
    "52f6c3bb-a15e-40a9-9d78-bc07eaa9778f",
    "547349b5-7598-40ba-80dc-bc7ed65e0aad",
    "5e8d3425-234e-488e-8a09-c62d048597db",
    "58199527-b821-47ba-abe8-401b34c98155",
    "56775fdc-ead0-45b8-84ab-c7bf9d11f8e8",
    "5f958c86-6a2e-4998-b31f-57b3d1ced411",
    "5601bbc9-04cb-4a22-84bc-4c0c2a5bd0ce",
)


def more_plugins_on_message(data) -> bool:
    """Call at the top of the page's on_message. True when the message was the More plugins list's own.
    Opens only the pages above, in the web browser."""
    if isinstance(data, str) and '"rl_more"' in data:
        try:
            import json as _json
            data = _json.loads(data)
        except ValueError:
            return False
    if not isinstance(data, dict) or "rl_more" not in data:
        return False
    if data["rl_more"] in RL_MORE_IDS:
        try:
            import webbrowser as _browser
            _browser.open_new_tab(RL_MORE_URL + data["rl_more"])
        except Exception:
            pass
    return True
# ==== 3D RoyaL Lab more plugins: end ====
