#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "requests>=2.28.0",
# ]
# ///
"""
Chocolatey Package Index Crawler

Crawls the Chocolatey Community Repository API to build a JSON index
of all public packages.

Run with: uv run --script crawler.py
"""

import json
import time
import signal
from datetime import datetime, timezone
from xml.etree import ElementTree as ET
from pathlib import Path
from urllib.parse import urljoin

import requests

# API Configuration
BASE_URL = "https://community.chocolatey.org/api/v2/"
PAGE_SIZE = 100
REQUEST_DELAY = 2  # seconds between requests
MAX_RETRIES = 3
RETRY_BACKOFF = 5  # seconds, multiplied by attempt number

# File paths
CHECKPOINT_FILE = Path("checkpoint.json")
OUTPUT_FILE = Path("chocolatey_index.json")

# XML namespaces for OData
NAMESPACES = {
    "atom": "http://www.w3.org/2005/Atom",
    "d": "http://schemas.microsoft.com/ado/2007/08/dataservices",
    "m": "http://schemas.microsoft.com/ado/2007/08/dataservices/metadata",
}


class ChocolateyCrawler:
    """Crawls the Chocolatey API to index all packages."""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "ChocolateyIndexCrawler/1.0",
            "Accept": "application/atom+xml",
        })
        self.packages = []
        self.checkpoint = self._load_checkpoint()
        self.interrupted = False

        # Handle Ctrl+C gracefully
        signal.signal(signal.SIGINT, self._handle_interrupt)

    def _handle_interrupt(self, signum, frame):
        """Handle keyboard interrupt gracefully."""
        print("\n\nInterrupt received. Saving progress...")
        self.interrupted = True

    def _load_checkpoint(self):
        """Load checkpoint from file if it exists."""
        if CHECKPOINT_FILE.exists():
            try:
                with open(CHECKPOINT_FILE, "r") as f:
                    checkpoint = json.load(f)
                print(f"Resuming from checkpoint: {checkpoint['packages_collected']} packages collected")
                # Load previously collected packages
                if OUTPUT_FILE.exists():
                    with open(OUTPUT_FILE, "r") as f:
                        data = json.load(f)
                        self.packages = data.get("packages", [])
                return checkpoint
            except (json.JSONDecodeError, KeyError) as e:
                print(f"Warning: Could not load checkpoint: {e}")
        return {
            "next_url": None,
            "packages_collected": 0,
            "last_updated": None,
        }

    def _save_checkpoint(self, next_url=None):
        """Save current progress to checkpoint file."""
        self.checkpoint["next_url"] = next_url
        self.checkpoint["packages_collected"] = len(self.packages)
        self.checkpoint["last_updated"] = datetime.now(timezone.utc).isoformat()
        with open(CHECKPOINT_FILE, "w") as f:
            json.dump(self.checkpoint, f, indent=2)

    def _save_index(self):
        """Save current packages to index file."""
        output = {
            "metadata": {
                "crawled_at": datetime.now(timezone.utc).isoformat(),
                "total_packages": len(self.packages),
                "source": BASE_URL,
            },
            "packages": sorted(self.packages, key=lambda p: p["id"].lower()),
        }
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        print(f"Saved {len(self.packages)} packages to {OUTPUT_FILE}")

    def _get_text(self, element, tag, default=None):
        """Safely get text content from an XML element."""
        child = element.find(tag, NAMESPACES)
        if child is not None and child.text:
            return child.text.strip()
        return default

    def _get_bool(self, element, tag, default=False):
        """Get boolean value from XML element."""
        text = self._get_text(element, tag)
        if text is None:
            return default
        return text.lower() == "true"

    def _get_int(self, element, tag, default=0):
        """Get integer value from XML element."""
        text = self._get_text(element, tag)
        if text is None:
            return default
        try:
            return int(text)
        except ValueError:
            return default

    def _parse_response(self, xml_text):
        """Parse XML response and extract package data and next link."""
        packages = []
        next_link = None

        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as e:
            print(f"XML parse error: {e}")
            return packages, next_link

        # Find the next link for pagination
        for link in root.findall("atom:link", NAMESPACES):
            if link.get("rel") == "next":
                next_link = link.get("href")
                break

        for entry in root.findall("atom:entry", NAMESPACES):
            props = entry.find("m:properties", NAMESPACES)
            if props is None:
                continue

            # Get the nupkg download URL from the content element
            nupkg_url = None
            content_elem = entry.find("atom:content", NAMESPACES)
            if content_elem is not None:
                nupkg_url = content_elem.get("src")

            # The package ID is in the atom:title element, not d:Id
            title_elem = entry.find("atom:title", NAMESPACES)
            package_id = title_elem.text.strip() if title_elem is not None and title_elem.text else None

            package = {
                # Core identification
                "id": package_id,
                "version": self._get_text(props, "d:Version"),
                "normalizedVersion": self._get_text(props, "d:NormalizedVersion"),
                "title": self._get_text(props, "d:Title"),

                # Download URL (nupkg)
                "nupkgUrl": nupkg_url,

                # Description and metadata
                "summary": self._get_text(props, "d:Summary"),
                "description": self._get_text(props, "d:Description"),
                "releaseNotes": self._get_text(props, "d:ReleaseNotes"),
                "authors": self._get_text(props, "d:Authors"),
                "owners": self._get_text(props, "d:Owners"),
                "copyright": self._get_text(props, "d:Copyright"),
                "tags": self._get_text(props, "d:Tags"),
                "language": self._get_text(props, "d:Language"),

                # URLs
                "projectUrl": self._get_text(props, "d:ProjectUrl"),
                "licenseUrl": self._get_text(props, "d:LicenseUrl"),
                "iconUrl": self._get_text(props, "d:IconUrl"),
                "galleryDetailsUrl": self._get_text(props, "d:GalleryDetailsUrl"),
                "packageSourceUrl": self._get_text(props, "d:PackageSourceUrl"),
                "projectSourceUrl": self._get_text(props, "d:ProjectSourceUrl"),
                "docsUrl": self._get_text(props, "d:DocsUrl"),
                "mailingListUrl": self._get_text(props, "d:MailingListUrl"),
                "bugTrackerUrl": self._get_text(props, "d:BugTrackerUrl"),
                "reportAbuseUrl": self._get_text(props, "d:ReportAbuseUrl"),

                # Statistics
                "downloadCount": self._get_int(props, "d:DownloadCount"),
                "versionDownloadCount": self._get_int(props, "d:VersionDownloadCount"),

                # Package file info
                "packageSize": self._get_int(props, "d:PackageSize"),
                "packageHash": self._get_text(props, "d:PackageHash"),
                "packageHashAlgorithm": self._get_text(props, "d:PackageHashAlgorithm"),

                # Dates
                "published": self._get_text(props, "d:Published"),
                "created": self._get_text(props, "d:Created"),
                "lastUpdated": self._get_text(props, "d:LastUpdated"),
                "lastEdited": self._get_text(props, "d:LastEdited"),

                # Dependencies
                "dependencies": self._get_text(props, "d:Dependencies"),
                "minClientVersion": self._get_text(props, "d:MinClientVersion"),

                # Version flags
                "isLatestVersion": self._get_bool(props, "d:IsLatestVersion"),
                "isAbsoluteLatestVersion": self._get_bool(props, "d:IsAbsoluteLatestVersion"),
                "isPrerelease": self._get_bool(props, "d:IsPrerelease"),

                # Approval/status
                "isApproved": self._get_bool(props, "d:IsApproved"),
                "packageStatus": self._get_text(props, "d:PackageStatus"),
                "packageSubmittedStatus": self._get_text(props, "d:PackageSubmittedStatus"),
                "packageTestResultStatus": self._get_text(props, "d:PackageTestResultStatus"),
                "packageTestResultStatusDate": self._get_text(props, "d:PackageTestResultStatusDate"),
                "packageValidationResultStatus": self._get_text(props, "d:PackageValidationResultStatus"),
                "packageValidationResultDate": self._get_text(props, "d:PackageValidationResultDate"),
                "packageCleanupResultDate": self._get_text(props, "d:PackageCleanupResultDate"),
                "packageReviewedDate": self._get_text(props, "d:PackageReviewedDate"),
                "packageApprovedDate": self._get_text(props, "d:PackageApprovedDate"),
                "packageReviewer": self._get_text(props, "d:PackageReviewer"),

                # Scan results
                "packageScanStatus": self._get_text(props, "d:PackageScanStatus"),
                "packageScanResultDate": self._get_text(props, "d:PackageScanResultDate"),
                "packageScanFlagResult": self._get_text(props, "d:PackageScanFlagResult"),

                # License
                "requireLicenseAcceptance": self._get_bool(props, "d:RequireLicenseAcceptance"),
                "licenseNames": self._get_text(props, "d:LicenseNames"),
                "licenseReportUrl": self._get_text(props, "d:LicenseReportUrl"),

                # Other
                "isDownloadCacheAvailable": self._get_bool(props, "d:IsDownloadCacheAvailable"),
                "downloadCacheStatus": self._get_text(props, "d:DownloadCacheStatus"),
                "downloadCacheDate": self._get_text(props, "d:DownloadCacheDate"),
                "downloadCache": self._get_text(props, "d:DownloadCache"),
            }

            # Only add if we have a valid package ID
            if package["id"]:
                packages.append(package)

        return packages, next_link

    def _fetch_page(self, url):
        """Fetch a single page of packages with retry logic."""
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                time.sleep(REQUEST_DELAY)
                response = self.session.get(url, timeout=30)

                if response.status_code == 200:
                    return self._parse_response(response.text)
                elif response.status_code == 429:
                    wait_time = RETRY_BACKOFF * attempt * 2
                    print(f"Rate limited. Waiting {wait_time}s before retry...")
                    time.sleep(wait_time)
                elif response.status_code == 406:
                    print(f"HTTP 406 - Query not acceptable: {url}")
                    return [], None
                else:
                    print(f"HTTP {response.status_code}: {response.text[:200]}")
                    if attempt < MAX_RETRIES:
                        time.sleep(RETRY_BACKOFF * attempt)

            except requests.exceptions.RequestException as e:
                print(f"Request error (attempt {attempt}/{MAX_RETRIES}): {e}")
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_BACKOFF * attempt)

        return [], None

    def crawl(self):
        """Main crawl loop."""
        start_time = datetime.now()

        print(f"Starting crawl at {start_time.isoformat()}")

        # Build set of existing package IDs for deduplication
        existing_ids = {pkg["id"] for pkg in self.packages}
        print(f"Starting with {len(existing_ids)} existing packages")

        # Start URL or resume from checkpoint
        if self.checkpoint.get("next_url"):
            url = self.checkpoint["next_url"]
            print(f"Resuming from: {url[:80]}...")
        else:
            # Start with IsLatestVersion filter using the Packages() endpoint
            url = f"{BASE_URL}Packages()?$filter=IsLatestVersion&$top={PAGE_SIZE}"
            print(f"Starting fresh crawl")

        page_count = 0
        new_packages = 0

        while url and not self.interrupted:
            page_count += 1
            page_packages, next_url = self._fetch_page(url)

            if not page_packages and not next_url:
                print(f"No packages returned, stopping.")
                break

            # Filter out duplicates and add new packages
            for pkg in page_packages:
                if pkg["id"] not in existing_ids:
                    self.packages.append(pkg)
                    existing_ids.add(pkg["id"])
                    new_packages += 1

            print(f"Page {page_count}: {len(page_packages)} packages, {new_packages} new (total: {len(self.packages)})")

            # Save checkpoint after each page
            self._save_checkpoint(next_url)

            # Save index every 10 pages to reduce disk writes
            if page_count % 10 == 0:
                self._save_index()

            if not next_url:
                print("No more pages (no next link)")
                break

            url = next_url

        # Final save
        self._save_index()

        # Clean up checkpoint on successful completion
        if not self.interrupted and CHECKPOINT_FILE.exists():
            CHECKPOINT_FILE.unlink()
            print("\nCheckpoint cleared - crawl completed successfully!")

        elapsed = datetime.now() - start_time
        print(f"\nCrawl {'interrupted' if self.interrupted else 'completed'} in {elapsed}")
        print(f"Total packages indexed: {len(self.packages)}")


def main():
    """Entry point."""
    print("=" * 60)
    print("Chocolatey Package Index Crawler")
    print("=" * 60)

    crawler = ChocolateyCrawler()
    crawler.crawl()


if __name__ == "__main__":
    main()
