#!/usr/bin/env python3

import sys
import re
import requests
import urllib.parse
from html import unescape


class DRArchive:

    def __init__(self):
        self.kb_url = "https://www.kb.dk"
        self.api_url = "https://www.kb.dk/ds-api/bff/v1"
        self.kaltura_api = "https://api.kaltura.nordu.net/api_v3/service/multirequest"

        self.partner_id = "397"
        self.widget_id = "_397"
        self.player_version = "html5:v7.310"

        self.session = requests.Session()

        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64; rv:136.0) "
                "Gecko/20100101 Firefox/136.0"
            ),
            "Accept": "application/json, text/plain, */*"
        })

    def authenticate(self):
        url = f"{self.api_url}/authenticate/"

        try:
            response = self.session.get(
                url,
                headers={
                    "Referer": f"{self.kb_url}/find-materiale/dr-arkivet/"
                },
                timeout=20
            )

            response.raise_for_status()
            return True

        except requests.RequestException as error:
            print(f"Authentication failed: {error}")
            return False

    def search(self, query, rows=10):
        url = f"{self.api_url}/proxy/search/"

        params = {
            "q": query,
            "facet": "false",
            "start": 0,
            "sort": "score desc",
            "rows": rows
        }

        try:
            response = self.session.get(
                url,
                params=params,
                headers={
                    "Referer": (
                        f"{self.kb_url}/find-materiale/dr-arkivet/find"
                    )
                },
                timeout=30
            )

            response.raise_for_status()
            return response.json()

        except requests.RequestException as error:
            print(f"Search error: {error}")

        except ValueError:
            print("Invalid JSON returned from search API")

        return None

    def get_documents(self, data):
        if not isinstance(data, dict):
            return []

        response = data.get("response", {})

        if isinstance(response, dict):
            documents = response.get("docs")

            if isinstance(documents, list):
                return documents

        for key in ("docs", "results", "items"):
            documents = data.get(key)

            if isinstance(documents, list):
                return documents

        return []

    def get_record(self, record_id):
        encoded_id = urllib.parse.quote(record_id, safe="")

        url = (
            f"{self.api_url}/proxy/record/"
            f"{encoded_id}?format=JSON-LD"
        )

        try:
            response = self.session.get(
                url,
                timeout=20
            )

            response.raise_for_status()
            return response.json()

        except (requests.RequestException, ValueError):
            return None

    def extract_strings(self, obj):
        result = []

        if isinstance(obj, dict):
            for value in obj.values():
                result.extend(self.extract_strings(value))

        elif isinstance(obj, list):
            for value in obj:
                result.extend(self.extract_strings(value))

        elif isinstance(obj, str):
            result.append(obj)

        return result

    def find_kaltura_id(self, record):
        if not record:
            return None

        strings = self.extract_strings(record)

        pattern = r"(?<![a-zA-Z0-9_])\d+_[a-zA-Z0-9]{6,}"

        for value in strings:
            match = re.search(pattern, value)

            if match:
                return match.group(0)

        return None

    def get_kaltura_data(self, entry_id):
        payload = {
            "1": {
                "service": "session",
                "action": "startWidgetSession",
                "widgetId": self.widget_id
            },
            "2": {
                "service": "baseEntry",
                "action": "list",
                "ks": "{1:result:ks}",
                "filter": {
                    "redirectFromEntryId": entry_id
                },
                "responseProfile": {
                    "type": 1,
                    "fields": (
                        "id,referenceId,name,duration,"
                        "thumbnailUrl,dataUrl,flavorParamsIds,"
                        "mediaType,type,status"
                    )
                }
            },
            "3": {
                "service": "baseEntry",
                "action": "getPlaybackContext",
                "entryId": "{2:result:objects:0:id}",
                "ks": "{1:result:ks}",
                "contextDataParams": {
                    "objectType": "KalturaContextDataParams",
                    "flavorTags": "all"
                }
            },
            "apiVersion": "3.3.0",
            "format": 1,
            "ks": "",
            "clientTag": self.player_version,
            "partnerId": self.partner_id
        }

        try:
            response = self.session.post(
                self.kaltura_api,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    "Referer": (
                        f"{self.kb_url}/find-materiale/dr-arkivet/"
                    )
                },
                timeout=30
            )

            response.raise_for_status()
            return response.json()

        except (requests.RequestException, ValueError):
            return None

    def extract_entry_id(self, data):
        try:
            objects = data[1].get("objects", [])

            if objects:
                return objects[0].get("id")

        except (IndexError, KeyError, TypeError):
            pass

        return None

    def generate_stream_url(self, data):
        try:
            context = data[2]
            sources = context.get("sources", [])

            if not sources:
                return None

            entry_id = self.extract_entry_id(data)

            if not entry_id:
                return None

            for source in sources:
                flavor_ids = source.get("flavorIds")

                if not flavor_ids:
                    continue

                if isinstance(flavor_ids, list):
                    flavor_id = flavor_ids[0]
                else:
                    flavor_id = str(flavor_ids).split(",")[0]

                return (
                    "https://vod-cache.kaltura.nordu.net"
                    f"/hls/p/{self.partner_id}"
                    f"/sp/{self.partner_id}00"
                    f"/serveFlavor/entryId/{entry_id}"
                    "/v/12"
                    f"/flavorId/{flavor_id}"
                    "/name/a.mp4/index.m3u8"
                )

        except (IndexError, KeyError, TypeError):
            pass

        return None

    def process_result(self, item, index):
        record_id = item.get("id")

        title = (
            item.get("title")
            or item.get("name")
            or item.get("title_ss")
            or "Ukendt titel"
        )

        if isinstance(title, list):
            title = title[0] if title else "Ukendt titel"

        title = unescape(str(title))

        if not record_id:
            print(f"\n{index}. {title} - mangler record ID")
            return

        record_url = (
            f"{self.kb_url}/find-materiale/dr-arkivet/post/"
            f"{record_id}"
        )

        record = self.get_record(record_id)

        if not record:
            print(f"\n{index}. {title} - kunne ikke hente record")
            return

        entry_id = self.find_kaltura_id(record)

        if not entry_id:
            print(f"\n{index}. {title} - intet Kaltura-ID")
            return

        kaltura_data = self.get_kaltura_data(entry_id)

        if not kaltura_data:
            print(f"\n{index}. {title} - kunne ikke hente stream-data")
            return

        stream_url = self.generate_stream_url(kaltura_data)

        print(f"\n{index}. {title}")
        print(f"   KB:     {record_url}")

        if stream_url:
            print(f"   Stream: {stream_url}")
        else:
            print("   Stream: Ikke tilgængelig")

    def run(self, query):
        print(f"\nSøgning: {query}\n")

        if not self.authenticate():
            print("Kunne ikke autentificere mod KB.")
            return

        data = self.search(query, rows=10)

        if not data:
            print("Søgningen mislykkedes.")
            return

        documents = self.get_documents(data)

        if not documents:
            print("Ingen resultater fundet.")
            return

        print(f"{len(documents)} resultater fundet")

        for index, item in enumerate(documents, start=1):
            try:
                self.process_result(item, index)

            except Exception as error:
                print(f"\n{index}. Fejl: {error}")

        print(f"\nFærdig. {len(documents)} resultater behandlet")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('Use: python3 kb_api.py "Dit søgeord"')
        sys.exit(1)

    search_term = " ".join(sys.argv[1:])

    archive = DRArchive()
    archive.run(search_term)
