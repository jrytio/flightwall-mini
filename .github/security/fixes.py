"""Reads Grype's reports for rebuild.sh. Standard library only.

fixes.py bump RELEASED.json requirements.txt     raise each pinned package to the first version that fixes all its findings
fixes.py compare RELEASED.json CANDIDATE.json    print what the candidate fixes, or nothing if it fixes nothing
"""
import collections, json, re, sys


def key(version):
    """Sorts plain releases like 3.14.5; None for anything else (1.0rc1, 2.0a3), which is never installed."""
    return tuple(map(int, version.split("."))) if re.fullmatch(r"\d+(\.\d+)*", version) else None


def name(package):
    return re.sub(r"[-_.]+", "-", package).lower()


def findings(report):
    """{(package, vulnerability id): (installed version, versions with the fix)}, only where a fix exists."""
    found = {}
    for m in report["matches"]:
        fix = m["vulnerability"]["fix"]
        if fix["state"] == "fixed":
            a = m["artifact"]
            found[(a["type"], name(a["name"]), m["vulnerability"]["id"])] = (a["version"], fix["versions"])
    return found


def bump(found, requirements):
    need = {}
    for (kind, package, _), (installed, versions) in found.items():
        now = key(installed)
        higher = [v for v in versions if now and key(v) and key(v) > now]
        if kind == "python" and higher:
            need[package] = max(need.get(package, "0"), min(higher, key=key), key=key)
    out = []
    for line in requirements.splitlines():
        m = re.fullmatch(r"([A-Za-z0-9._-]+)==(\S+)", line.strip())
        out.append(f"{m[1]}=={need[name(m[1])]}" if m and name(m[1]) in need else line)
    return "\n".join(out) + "\n"


def compare(released, candidate):
    gone = collections.defaultdict(set)
    for (kind, package, vulnerability), (version, _) in released.items():
        if (kind, package, vulnerability) not in candidate:
            gone[(kind, package, version)].add(vulnerability)
    return [f"{package} {version}: {' '.join(sorted(ids))}" for (kind, package, version), ids in sorted(gone.items())]


if __name__ == "__main__":
    with open(sys.argv[2]) as f:
        released = findings(json.load(f))
    if sys.argv[1] == "bump":
        with open(sys.argv[3]) as f:
            text = bump(released, f.read())
        with open(sys.argv[3], "w") as f:
            f.write(text)
    else:
        with open(sys.argv[3]) as f:
            print("\n".join(compare(released, findings(json.load(f)))))
