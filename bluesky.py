import os
import secrets
import time

import regex
from atproto import Client, models
from atproto.exceptions import BadRequestError

POST = "app.bsky.feed.post"


def tid():
    # The Python SDK validates TIDs but has no generator. ATProto uses
    # sortable base32, with 10 random clock bits below the microseconds.
    alphabet = "234567abcdefghijklmnopqrstuvwxyz"
    value = (time.time_ns() // 1000 << 10) | secrets.randbits(10)
    return "".join(alphabet[(value >> shift) & 31] for shift in range(60, -1, -5))


def record(post, now):
    prefix = post["published"][:10] + " · "
    title = " ".join(post["title"].split())
    url = post["url"]
    suffix = "\n" + url
    room = 300 - len(regex.findall(r"\X", prefix + suffix))
    budget = 3000 - len((prefix + suffix).encode())
    if len(title.encode()) > budget or len(regex.findall(r"\X", title)) > room:
        parts = []
        budget -= len("…".encode())
        for part in regex.findall(r"\X", title):
            budget -= len(part.encode())
            if budget < 0 or len(parts) >= room - 1:
                break
            parts.append(part)
        title = "".join(parts).rstrip() + "…"
    text = prefix + title + suffix
    end = len(text.encode())
    start = end - len(url.encode())
    if end > 3000 or len(regex.findall(r"\X", text)) > 300:
        raise ValueError("URL too long for Bluesky")
    facet = {
        "index": {"byteStart": start, "byteEnd": end},
        "features": [{"$type": "app.bsky.richtext.facet#link", "uri": url}],
    }
    model = models.AppBskyFeedPost.Record(
        text=text, created_at=now.isoformat(), facets=[facet]
    )
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


class Bluesky:
    def __init__(self):
        client = Client()
        self.did = client.login(
            os.environ["BSKY_HANDLE"], os.environ["BSKY_PASSWORD"]
        ).did
        self.repo = client.com.atproto.repo

    def ensure(self, key, payload):
        params = dict(repo=self.did, collection=POST, rkey=key)
        uri = f"at://{self.did}/{POST}/{key}"
        try:
            result = self.repo.get_record(params)
        except BadRequestError as exc:
            if getattr(exc.response.content, "error", None) != "RecordNotFound":
                raise
            data = models.ComAtprotoRepoCreateRecord.Data(**params, record=payload)
            result = self.repo.create_record(data)
        else:
            actual = result.model_dump(mode="json", by_alias=True, exclude_none=True)
            if actual["value"] != payload:
                raise ValueError("Different record at pending key")
        if str(result.uri) != uri or not result.cid:
            raise ValueError("Unconfirmed record")
        return uri
