"""常量、路径、颜色以及 CLI 文案。"""
from __future__ import annotations

import argparse
import json

from . import state as mod_state



def cli_tr(text) -> str:
    value = str(text)
    if mod_state.CLI_LANG != "en":
        return value
    for zh in sorted(mod_state.CLI_EN, key=len, reverse=True):
        value = value.replace(zh, mod_state.CLI_EN[zh])
    return value



class LocalizedHelpFormatter(argparse.RawDescriptionHelpFormatter):
    def _split_lines(self, text, width):
        return super()._split_lines(cli_tr(text), width)

    def _fill_text(self, text, width, indent):
        return super()._fill_text(cli_tr(text), width, indent)



def resolve_cli_language(argv: list[str]) -> str:
    for i, arg in enumerate(argv):
        if arg == "--lang" and i + 1 < len(argv):
            return argv[i + 1] if argv[i + 1] in ("zh", "en") else "zh"
        if arg.startswith("--lang="):
            value = arg.split("=", 1)[1]
            return value if value in ("zh", "en") else "zh"
        if not arg.startswith("-"):
            break
    try:
        data = json.loads(mod_state.STORE_PATH.read_text("utf-8"))
        lang = (data.get("settings") or {}).get("language")
        return lang if lang in ("zh", "en") else "zh"
    except Exception:
        return "zh"



def c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if mod_state.COLOR else text



def dim(t):  return c(t, "2")

def bold(t): return c(t, "1")

def green(t): return c(t, "32")

def yellow(t): return c(t, "33")

def red(t):  return c(t, "31")

def cyan(t): return c(t, "36")
