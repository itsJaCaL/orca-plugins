# ---------------------------------------------------------
# REPORT A PROBLEM - shared block, keep identical in every plugin.
# Opens the user's own browser on a GitHub issue form with the plugin name,
# plugin version, OrcaSlicer version and OS already filled in.
# Nothing is sent by the plugin and no network or file permission is needed:
# webbrowser only hands a link to the system browser. Logs never go in the
# link. If the user wants to add a log, they attach it themselves.
# Draft: not yet tried inside OrcaSlicer.
# ---------------------------------------------------------
import platform
import urllib.parse
import webbrowser

_RI_REPO = "https://github.com/itsJaCaL/orca-plugins"
_RI_MAX_URL = 1800          # GitHub answers 414 on very long links; stay well under


def _ri_orca_version() -> str:
    try:
        info = orca.host.app_info()            # noqa: F821  (orca is provided by OrcaSlicer)
        if isinstance(info, dict):
            return str(info.get("version", "?"))
        return str(getattr(info, "version", "?"))
    except Exception:
        return "?"


def report_issue_url(plugin_name: str, plugin_version: str, what: str = "") -> str:
    """The issue form link with the safe details filled in. `what` is a short title only."""
    fields = {
        "template": "bug_report.yml",
        "labels": "bug,needs-triage",
        "title": ("[%s] %s" % (plugin_name, what.strip()))[:90],
        "plugin": plugin_name,
        "plugin_version": plugin_version,
        "orca_version": _ri_orca_version(),
        "os": "%s %s" % (platform.system(), platform.release()),
    }
    url = _RI_REPO + "/issues/new?" + urllib.parse.urlencode(fields, quote_via=urllib.parse.quote)
    return url[:_RI_MAX_URL]


def open_report_issue(plugin_name: str, plugin_version: str, what: str = "") -> tuple[bool, str]:
    """Open the form in the system browser. Returns (opened, url) so the UI can show the
    link to copy when no browser opens."""
    url = report_issue_url(plugin_name, plugin_version, what)
    try:
        return bool(webbrowser.open_new_tab(url)), url
    except Exception:
        return False, url
