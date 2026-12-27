import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
CURSEFORGE_API_KEY = os.environ.get("CURSEFORGE_API_KEY", "").strip()
CURSEFORGE_AUTHOR_ID = os.environ.get("CURSEFORGE_AUTHOR_ID", "").strip()
CURSEFORGE_USERNAME = os.environ.get("CURSEFORGE_USERNAME", "ariosgameover").strip()
MODRINTH_USERNAME = os.environ.get("MODRINTH_USERNAME", "").strip()
STATE_FILE = "state.json"

MINECRAFT_GAME_ID = 432
CURSEFORGE_MODS_CLASS_ID = 6


def build_support_footer(mod_name: str) -> str:
    return (
        f"\n\n---\n"
        f"**المود:** {mod_name}\n"
        f"إذا أعجبك المود، لا تنسَ دعمنا ومشاركته مع أصدقائك ونشره! ❤️🔁"
    )


def fetch_curseforge_mods() -> list[dict]:
    if not CURSEFORGE_API_KEY:
        print("[CurseForge] Skipped: CURSEFORGE_API_KEY is not set.")
        return []

    params = {
        "gameId": str(MINECRAFT_GAME_ID),
        "classId": str(CURSEFORGE_MODS_CLASS_ID),
        "sortField": "1",  # Featured / updated; we track all IDs
        "sortOrder": "desc",
        "pageSize": "50",
    }
    if CURSEFORGE_AUTHOR_ID:
        params["authorId"] = CURSEFORGE_AUTHOR_ID
    elif CURSEFORGE_USERNAME:
        params["searchFilter"] = CURSEFORGE_USERNAME
    else:
        print("[CurseForge] Skipped: set CURSEFORGE_AUTHOR_ID or CURSEFORGE_USERNAME.")
        return []

    url = f"https://api.curseforge.com/v1/mods/search?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        url,
        headers={
            "x-api-key": CURSEFORGE_API_KEY,
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body_preview = e.read().decode("utf-8", "replace")[:300]
        print(
            f"[CurseForge] HTTPError code={e.code} reason={e.reason} "
            f"key_hint=(len={len(CURSEFORGE_API_KEY)}, starts_with_$2a$={CURSEFORGE_API_KEY.startswith('$2a$')}) "
            f"body={body_preview!r}",
            file=sys.stderr,
        )
        raise

    results = []
    for mod in payload.get("data", []):
        authors = mod.get("authors", [])
        if not CURSEFORGE_AUTHOR_ID and CURSEFORGE_USERNAME:
            target = CURSEFORGE_USERNAME.lower()
            if not any((a.get("name") or "").lower() == target for a in authors):
                continue

        mod_id = str(mod.get("id", "")).strip()
        if not mod_id:
            continue

        name = (mod.get("name") or "New Mod").strip()
        summary = (mod.get("summary") or "").strip()
        mod_url = (mod.get("links", {}).get("websiteUrl") or f"https://www.curseforge.com/projects/{mod_id}").strip()
        logo_url = (mod.get("logo") or {}).get("thumbnailUrl") or (mod.get("logo") or {}).get("url")
        author_name = authors[0].get("name", "CurseForge") if authors else "CurseForge"

        results.append(
            {
                "key": f"cf:{mod_id}",
                "platform": "CurseForge",
                "author": author_name,
                "name": name,
                "summary": summary,
                "url": mod_url,
                "image_url": logo_url,
            }
        )
    return results


def fetch_modrinth_mods() -> list[dict]:
    if not MODRINTH_USERNAME:
        return []

    url = f"https://api.modrinth.com/v2/user/{urllib.parse.quote(MODRINTH_USERNAME)}/projects"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "mod-discord-notifier/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        projects = json.loads(resp.read().decode("utf-8"))

    results = []
    for proj in projects:
        status = (proj.get("status") or "").lower()
        if status and status != "approved":
            continue

        pid = (proj.get("id") or "").strip()
        slug = (proj.get("slug") or pid).strip()
        if not pid:
            continue

        name = (proj.get("title") or "New Mod").strip()
        summary = (proj.get("description") or "").strip()
        results.append(
            {
                "key": f"mr:{pid}",
                "platform": "Modrinth",
                "author": MODRINTH_USERNAME,
                "name": name,
                "summary": summary,
                "url": f"https://modrinth.com/mod/{slug}",
                "image_url": proj.get("icon_url"),
            }
        )
    return results


def post_to_discord(mod: dict) -> int:
    if not WEBHOOK_URL:
        raise RuntimeError("DISCORD_WEBHOOK_URL is missing.")

    footer_text = build_support_footer(mod["name"])
    max_summary = max(0, 4096 - len(footer_text))
    summary = mod["summary"]
    if len(summary) > max_summary:
        summary = summary[: max(0, max_summary - 3)] + "..."

    embed = {
        "author": {"name": f"{mod['platform']} • {mod['author']}"[:256]},
        "title": f"🚀 مود جديد: {mod['name']}"[:256],
        "url": mod["url"],
        "description": f"{summary}{footer_text}",
        "color": 0xF16436 if mod["platform"] == "CurseForge" else 0x1BD96A,
    }
    if mod.get("image_url"):
        embed["thumbnail"] = {"url": mod["image_url"]}

    payload = {"embeds": [embed]}
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        WEBHOOK_URL,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.status


def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if content:
                return json.loads(content)
    return {"seen_mods": []}


def save_state(state: dict) -> None:
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
        f.write("\n")


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    seed_only = "--seed" in sys.argv

    if not dry_run and not seed_only and not WEBHOOK_URL:
        print("Error: DISCORD_WEBHOOK_URL is not set.", file=sys.stderr)
        return 1

    state = load_state()
    seen = set(state.get("seen_mods", []))
    all_mods: list[dict] = []
    errors = 0

    try:
        all_mods.extend(fetch_curseforge_mods())
    except Exception as exc:
        errors += 1
        print(f"[CurseForge] Error: {exc}", file=sys.stderr)

    try:
        all_mods.extend(fetch_modrinth_mods())
    except Exception as exc:
        errors += 1
        print(f"[Modrinth] Error: {exc}", file=sys.stderr)

    if not all_mods:
        print("No mods returned from configured platforms.")
        return 1 if errors else 0

    new_mods = [m for m in all_mods if m["key"] not in seen]
    if not new_mods:
        print(f"No new mods (tracking {len(seen)} existing mod(s)).")
        return 1 if errors else 0

    if dry_run:
        for mod in new_mods:
            print(f"[DRY RUN] [{mod['platform']}] {mod['name']} -> {mod['url']}")
        return 1 if errors else 0

    if seed_only:
        for mod in new_mods:
            seen.add(mod["key"])
        state["seen_mods"] = sorted(seen)
        save_state(state)
        print(f"Seeded {len(new_mods)} existing mod(s) without posting to Discord.")
        return 1 if errors else 0

    updated = False
    for mod in new_mods:
        try:
            status = post_to_discord(mod)
            if status in (200, 204):
                seen.add(mod["key"])
                updated = True
                print(f"[{mod['platform']}] Posted new mod: {mod['name']}")
            else:
                errors += 1
                print(f"[{mod['platform']}] Unexpected Discord status {status} for {mod['name']}", file=sys.stderr)
        except Exception as exc:
            errors += 1
            print(f"[{mod['platform']}] Failed to post {mod['name']}: {exc}", file=sys.stderr)

    if updated:
        state["seen_mods"] = sorted(seen)
        save_state(state)

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
