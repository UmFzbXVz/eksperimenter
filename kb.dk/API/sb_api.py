#!/usr/bin/env python3

import sys
import time
import re
import requests
import urllib.parse

from urllib.parse import urljoin, urlsplit, urlunsplit


class Mediestream:
    def __init__(self):
        self.base_url = "https://www2.statsbiblioteket.dk"
        self.api_url = (
            f"{self.base_url}/mediestream/services/search/")
        self.metadata_url = (
            f"{self.base_url}/mediestream/services/record/")
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 Chrome/120.0.0.0 "
                "Safari/537.36"),
            "Accept": "application/json, text/javascript, */*",
            "Referer": (
                f"{self.base_url}/mediestream/search/")})
        self.results_per_page = 10

    def search(self, query, page=1):
        start = (page - 1) * self.results_per_page
        params = {
            "query": query,
            "allowedonly": "true",
            "sort": "",
            "start": start,
            "_": int(time.time() * 1000)}
        try:
            response = self.session.get(
                self.api_url,
                params=params,
                timeout=30)
            response.raise_for_status()
            
            return response.json()

        except requests.RequestException as error:
            print(f"Søgefejl: {error}")

        except ValueError:
            print("Kunne ikke parse JSON-svaret.")
        return None

    def parse_results(self, data):
        if not isinstance(data, dict):
            return [], 0

        info = data.get("info", {})
        hitcount = int(info.get("hitcount", 0))
        results = []
        
        for group in data.get("groups", []):
            records = group.get("records", [])
            
            if not records:
                continue

            record = records[0]
            record_id = record.get("recordId", "")

            if not record_id:
                continue

            match = re.search(
                r"([a-f0-9]{8}-[a-f0-9]{4}-"
                r"[a-f0-9]{4}-[a-f0-9]{4}-"
                r"[a-f0-9]{12})",
                record_id,
                re.IGNORECASE)

            uuid = match.group(1) if match else ""
            results.append({
                "record_id": record_id,
                "uuid": uuid,
                "title": record.get(
                    "title",
                    "Ukendt titel"),
                "date": record.get(
                    "dateTime",
                    ""),
                "channel": record.get(
                    "channelnameHuman",
                    ""),
                "description": record.get(
                    "shortRecordDescription",
                    ""),
                "thumbnail": record.get(
                    "thumbnailID",
                    ""),
                "media_type": record.get(
                    "type",
                    "")})

        return results, hitcount

    def generate_urls(self, result, query):
        record_id = result["record_id"]
        uuid = result["uuid"]
        encoded_query = urllib.parse.quote(
            query,
            safe="")

        # AVISARTIKLER

        if ("doms_newspaperCollection" in record_id or result["media_type"] == "avisartikel"):
            match = re.search(
                r"uuid:([a-f0-9-]{36})",
                record_id,
                re.IGNORECASE)

            if not match:
                raise ValueError(f"Kunne ikke udtrække avis-UUID: {record_id}")

            uuid = match.group(1)
            record_id = (
                f"doms_aviser_page:uuid:{uuid}")

            encoded_record_id = urllib.parse.quote(
                record_id,
                safe="")
            record_url = (
                f"{self.base_url}/mediestream/avis/record/"
                f"{encoded_record_id}/query/{encoded_query}")

            permanent_url = (f"http://hdl.handle.net/109.3.1/uuid:{uuid}")

            return (
                record_url,
                permanent_url,
                "Ikke tilgængelig")

        # ØVRIGE MEDIETYPER

        encoded_record_id = urllib.parse.quote(
            record_id,
            safe=":")

        record_url = (
            f"{self.base_url}/mediestream/record/"
            f"{encoded_record_id}/query/{encoded_query}")

        if uuid:
            permanent_url = (f"http://hdl.handle.net/109.3.1/uuid:{uuid}")

        else:
            permanent_url = "Ikke tilgængelig"
            
        stream_url = "Ikke tilgængelig"
        if "radioTV" in record_id:
            stream_url = self.get_stream(
                record_id,
                query)

        return record_url, permanent_url, stream_url

    def get_stream(self, record_id, query):

        params = {
            "id": record_id,
            "type": "Stream",
            "query": query,
            "_": int(time.time() * 1000)
        }

        try:

            response = self.session.get(
                self.metadata_url,
                params=params,
                timeout=20)
            response.raise_for_status()
            metadata = response.json()

            if not metadata:
                return "Ingen stream fundet"

            playlist_url = metadata[0].get("info", {}).get("url", [None])[0]

            if not playlist_url:
                return "Ingen playlist fundet"

            playlist_response = self.session.get(
                playlist_url,
                timeout=20)

            playlist_response.raise_for_status()
            for line in playlist_response.text.splitlines():
                line = line.strip()
                if line.startswith("chunklist_"):
                    chunklist_url = urljoin(
                        playlist_response.url,
                        line)
                    parsed = urlsplit(chunklist_url)

                    return urlunsplit((
                        parsed.scheme,
                        parsed.netloc,
                        parsed.path,
                        "",
                        ""))

        except (
            requests.RequestException,
            ValueError,
            IndexError
        ) as error:

            print(
                f"Kunne ikke finde stream "
                f"for {record_id}: {error}"
            )

        return "Ingen stream fundet"

    def process_result(self, result, index, query):

        record_url, permanent_url, stream_url = (
            self.generate_urls(result, query)
        )

        title = result["title"].strip()
        date = result["date"].strip()
        channel = result["channel"].strip()
        description = result["description"].strip()
        print(f"\n{index}. {title}")

        if date:
            print(f"   Dato:         {date}")

        if channel:
            print(f"   Kanal:        {channel}")
        if description:
            print(f"   Beskrivelse:  {description}")
        print(f"   Medietype:    {result['media_type']}")
        print(f"   Record ID:    {result['record_id']}")
        print(f"   SB:           {record_url}")
        print(f"   Permanent:    {permanent_url}")

        if stream_url != "Ikke tilgængelig":
            print(f"   Stream:       {stream_url}")

    def run(self, query, page=1):
        print(f"\nSøgning: {query}")
        print(f"Side: {page}\n")
        data = self.search(query, page)

        if not data:
            return
        results, hitcount = self.parse_results(data)

        if not results:
            print("Ingen resultater fundet.")
            return

        print(
            f"{hitcount:,} samlede søgeresultater "
            f"({len(results)} vist)")

        for index, result in enumerate(results, start=1):
            try:
                self.process_result(
                    result,
                    index,
                    query)
            except Exception as error:
                print(f"\n{index}. Fejl: {error}")
        print(
            f"\nFærdig. Side {page} "
            f"({len(results)} resultater).")


if __name__ == "__main__":

    if len(sys.argv) < 2:
        print('Brug: python3 sb_api.py "Mit søgeord"')
        sys.exit(1)

    query = sys.argv[1]
    page = 1

    if len(sys.argv) >= 3:
        try:
            page = int(sys.argv[2])
            if page < 1:
                raise ValueError

        except ValueError:
            print("Sidetal skal være et positivt heltal.")
            sys.exit(1)

    archive = Mediestream()
    archive.run(query, page)
