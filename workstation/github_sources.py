"""Read immutable public GitHub text sources cited in a research prompt."""
import re
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_SOURCE_BYTES = 256 * 1024
BLOB_URL = re.compile(
    r"https://github\.com/([A-Za-z0-9_-]+)/([A-Za-z0-9_.-]+)/blob/"
    r"([a-fA-F0-9]{40})/([A-Za-z0-9_./-]+?\.(?:txt|md))(?:#L[0-9]+(?:-L[0-9]+)?)?",
    re.ASCII | re.IGNORECASE,
)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_pinned_text(url, prompt):
    # Accept only a URL supplied verbatim in this request.
    match = BLOB_URL.fullmatch(url)
    if not match or url not in re.findall(r'https://[^\s<>")\],]+', prompt):
        raise ValueError("Paste a public GitHub .txt or .md blob URL pinned to a full commit SHA.")
    owner, repo, revision, path = match.groups()
    if any(part in ("", ".", "..") for part in (repo, *path.split("/"))):
        raise ValueError("The GitHub source path is invalid.")
    raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{revision.lower()}/{path}"
    try:
        request = Request(raw_url, headers={"Accept": "text/plain", "User-Agent": "FishingForAlphas/1"})
        with build_opener(NoRedirect()).open(request, timeout=8) as response:
            payload = response.read(MAX_SOURCE_BYTES + 1)
    except (URLError, TimeoutError, OSError) as exc:
        raise ValueError("The pinned GitHub source could not be retrieved. Check the commit, path and public access.") from exc
    if len(payload) > MAX_SOURCE_BYTES:
        raise ValueError("The GitHub source exceeds the 256 KiB size limit.")
    try:
        return path.rsplit("/", 1)[-1], payload.decode("utf-8"), revision.lower()
    except UnicodeDecodeError as exc:
        raise ValueError("The GitHub source must contain UTF-8 text.") from exc
