"""Export an approved Facebook profile or group draft for manual posting."""
from datetime import date
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from uuid import uuid4


def export_kit(dashboard, draft_id, options):
    with dashboard.connect() as db:
        post = db.execute("SELECT body,destination FROM drafts WHERE id=? AND status='approved' "
                          "AND page_id IS NULL", (draft_id,)).fetchone()
    if not post:
        raise ValueError("Approve a profile or group draft first.")
    url = post["destination"]
    if (urlsplit(url).hostname not in {"facebook.com", "www.facebook.com"} or
            not re.fullmatch(r"https://[A-Za-z0-9./_?=&%-]+", url)):
        raise ValueError("Choose a Facebook destination.")
    root = dashboard.path.parent / "publish-kits"
    root.mkdir(exist_ok=True)
    target = root / f"{date.today()}-fb-{draft_id}-{uuid4().hex[:8]}"
    tags = re.findall(r"(?<!\w)#\w+", post["body"])
    with TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp) / "kit"
        work.mkdir()
        for name, content in (("caption.txt", post["body"]), ("hashtags.txt", " ".join(tags)),
                              ("first-comment.txt", str(options.get("first_comment", ""))),
                              ("open-facebook.desktop", f"[Desktop Entry]\nType=Link\nName=Open Facebook\nURL={url}")):
            (work / name).write_text(content + "\n", encoding="utf-8")
        for name, key in (("video.mp4", "video"), ("cover.png", "cover")):
            if options.get(key):
                source = Path(options[key])
                if not source.is_file() or source.suffix.lower() != Path(name).suffix:
                    raise ValueError(f"Choose a valid {name} file.")
                shutil.copyfile(source, work / name)
        work.rename(target)
    return {"directory": str(target), "destination": url, "clipboard_text": post["body"]}
