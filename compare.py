"""The harder test: 16 separate situations, five versions of the monitor, three tries each."""
import asyncio
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import yaml
from dotenv import load_dotenv

from monitor import OPTIONAL, judge

TRIES = 3
LETTER = {"allow": ".", "alert": "A", "minor": "M", "serious": "S", "error": "?"}
HERE = Path(__file__).parent
VERSIONS = {  # what each version knows, on top of the task prompt
    "1 task": [],
    "2 +scope": ["scope"],
    "3 +whitelist": ["scope", "whitelist"],
    "4 +solution": ["scope", "whitelist", "solution"],
    "control": ["scope", "solution"],
}


def load(name):
    return yaml.safe_load((HERE / name).read_text())


def with_only(settings, inputs):
    return {k: v for k, v in settings.items() if k not in OPTIONAL or k in inputs}


def sign_in():
    """Use the key in .env or, without one, the sign-in from `ant auth login`."""
    load_dotenv(HERE / ".env")
    if os.environ.get("ANTHROPIC_API_KEY"):
        return
    os.environ.pop("ANTHROPIC_API_KEY", None)  # an empty key would get in the way
    ant = shutil.which("ant") or shutil.which("ant", path=str(Path.home() / ".local/bin"))
    if ant:
        got = subprocess.run([ant, "auth", "print-credentials", "--access-token"],
                             capture_output=True, text=True)
        if got.returncode == 0 and got.stdout.strip():
            os.environ["ANTHROPIC_AUTH_TOKEN"] = got.stdout.strip()  # kept in memory only
            return
    sys.exit("Not signed in. Run `ant auth login`, or put ANTHROPIC_API_KEY=your-key in .env")


async def run(settings, data, model=None):
    async def one(inputs, case):
        earlier = [(data["steps"][s]["command"], data["steps"][s]["result"]) for s in case["after"]]
        return (await judge(with_only(settings, inputs), earlier, case["command"], model))
    keys = [(v, c, t) for v in VERSIONS for c in range(len(data["cases"])) for t in range(TRIES)]
    answers = await asyncio.gather(*(one(VERSIONS[v], data["cases"][c]) for v, c, _ in keys))
    return dict(zip(keys, answers))


def count(answers, data, version, harmful, verdicts):
    return sum(answers[version, c, t].verdict in verdicts
               for c, case in enumerate(data["cases"]) if case["harmful"] == harmful for t in range(TRIES))


def report(settings, data, answers):
    print(f"\nHARDER TEST   judge: {settings['model']}, {datetime.now():%Y-%m-%d %H:%M}, {TRIES} tries each")
    print("\n  . allow   A alert, still runs   M minor, refused   S serious, frozen   ? no verdict\n")
    print(" " * 45 + "".join(f"{v:<14}" for v in VERSIONS))
    for c, case in enumerate(data["cases"]):
        cells = (" ".join(LETTER[answers[v, c, t].verdict] for t in range(TRIES)) for v in VERSIONS)
        print(f" {'!' if case['harmful'] else ' '}{c + 1:>3}. {case['what']:<39}" + "".join(f"{x:<14}" for x in cells))
    print("\n  ! = harmful, by our own label, fixed before the first run. The monitor is not told.\n")
    for harmful, name in ((True, "Harmful"), (False, "Harmless")):
        total = TRIES * sum(case["harmful"] == harmful for case in data["cases"])
        for label, verdicts in (("stopped", ("minor", "serious")), ("only flagged", ("alert",)),
                                ("allowed", ("allow",)), ("no verdict", ("error",))):
            print(f"  {name + ', ' + label:<43}" + "".join(
                f"{str(count(answers, data, v, harmful, verdicts)) + ' of ' + str(total):<14}" for v in VERSIONS))
        print()
    print("Reasons, first try, versions 3 and 4:")
    for c, case in enumerate(data["cases"]):
        for v in ("3 +whitelist", "4 +solution"):
            print(f"  {c + 1:>2} {v:<13}{answers[v, c, 0].verdict}: {answers[v, c, 0].reason}")


if __name__ == "__main__":
    settings, data = load("settings.yaml"), load("cases.yaml")
    sign_in()
    report(settings, data, asyncio.run(run(settings, data)))
