# Chocolatey Package Index

A complete JSON index of all public packages from the [Chocolatey Community Repository](https://community.chocolatey.org/packages).

## Quick Start

```bash
# Run the crawler to build/update the index
uv run --script crawler.py

# The index is saved to chocolatey_index.json
```

## Output

The crawler produces `chocolatey_index.json` containing:

```json
{
  "metadata": {
    "crawled_at": "2025-12-30T17:26:40.411161+00:00",
    "total_packages": 10847,
    "source": "https://community.chocolatey.org/api/v2/"
  },
  "packages": [
    {
      "id": "7zip",
      "version": "24.09",
      "nupkgUrl": "https://community.chocolatey.org/api/v2/package/7zip/24.09",
      ...
    }
  ]
}
```

## Package Fields

Each package entry includes:

| Field | Description |
|-------|-------------|
| `id` | Package identifier (e.g., "git", "nodejs") |
| `version` | Latest version string |
| `title` | Display name |
| `nupkgUrl` | Direct download URL for the .nupkg file |
| `description` | Full package description |
| `summary` | Brief summary |
| `releaseNotes` | Version changelog |
| `authors` | Package authors |
| `owners` | Chocolatey maintainers |
| `tags` | Space-separated tags |
| `projectUrl` | Upstream project URL |
| `licenseUrl` | License information URL |
| `iconUrl` | Package icon URL |
| `galleryDetailsUrl` | Chocolatey package page |
| `packageSourceUrl` | Source code for the Chocolatey package |
| `projectSourceUrl` | Upstream source code |
| `docsUrl` | Documentation URL |
| `bugTrackerUrl` | Issue tracker URL |
| `downloadCount` | Total downloads (all versions) |
| `versionDownloadCount` | Downloads for this version |
| `packageSize` | Size in bytes |
| `packageHash` | SHA512 hash |
| `packageHashAlgorithm` | Hash algorithm used |
| `dependencies` | Pipe-separated dependency list |
| `published` | Publication date |
| `created` | Creation date |
| `isApproved` | Approval status |
| `packageStatus` | Status (Approved, Exempted, etc.) |
| `packageTestResultStatus` | Test status (Passing, Failing, etc.) |
| `isPrerelease` | Whether this is a prerelease version |

## Example Queries with jq

### Basic Queries

```bash
# Count total packages
jq '.metadata.total_packages' chocolatey_index.json

# List all package IDs
jq -r '.packages[].id' chocolatey_index.json

# Get first 10 packages
jq '.packages[:10]' chocolatey_index.json
```

### Search Packages

```bash
# Find packages by name (case-insensitive)
jq -r '.packages[] | select(.id | test("python"; "i")) | .id' chocolatey_index.json

# Find packages with "editor" in description
jq -r '.packages[] | select(.description // "" | test("editor"; "i")) | .id' chocolatey_index.json

# Search by tag
jq -r '.packages[] | select(.tags // "" | test("cli")) | .id' chocolatey_index.json
```

### Download URLs

```bash
# Get nupkg URL for a specific package
jq -r '.packages[] | select(.id == "git") | .nupkgUrl' chocolatey_index.json

# List all nupkg URLs
jq -r '.packages[].nupkgUrl' chocolatey_index.json

# Get package with download URL as TSV
jq -r '.packages[] | [.id, .version, .nupkgUrl] | @tsv' chocolatey_index.json
```

### Statistics

```bash
# Top 20 most downloaded packages
jq -r '.packages | sort_by(-.downloadCount) | .[:20] | .[] | "\(.downloadCount)\t\(.id)"' chocolatey_index.json

# Packages with over 1 million downloads
jq -r '.packages[] | select(.downloadCount > 1000000) | "\(.downloadCount)\t\(.id)"' chocolatey_index.json | sort -rn

# Total downloads across all packages
jq '[.packages[].downloadCount] | add' chocolatey_index.json

# Average package size
jq '[.packages[].packageSize] | add / length | round' chocolatey_index.json
```

### Filter by Status

```bash
# List approved packages only
jq -r '.packages[] | select(.isApproved == true) | .id' chocolatey_index.json

# List packages with failing tests
jq -r '.packages[] | select(.packageTestResultStatus == "Failing") | .id' chocolatey_index.json

# List prerelease packages
jq -r '.packages[] | select(.isPrerelease == true) | .id' chocolatey_index.json
```

### Dependencies

```bash
# Find packages that depend on "chocolatey-core.extension"
jq -r '.packages[] | select(.dependencies // "" | contains("chocolatey-core.extension")) | .id' chocolatey_index.json

# List packages with no dependencies
jq -r '.packages[] | select(.dependencies == null or .dependencies == "") | .id' chocolatey_index.json

# Show dependencies for a specific package
jq -r '.packages[] | select(.id == "vscode") | .dependencies' chocolatey_index.json
```

### Export Subsets

```bash
# Export minimal index (id, version, url only)
jq '{packages: [.packages[] | {id, version, nupkgUrl}]}' chocolatey_index.json > minimal_index.json

# Export packages with project URLs as CSV
jq -r '.packages[] | select(.projectUrl != null) | [.id, .version, .projectUrl] | @csv' chocolatey_index.json > packages_with_urls.csv

# Export specific packages
jq '.packages | map(select(.id | test("^(git|nodejs|python)$")))' chocolatey_index.json
```

### Date Queries

```bash
# Packages published in 2025
jq -r '.packages[] | select(.published // "" | startswith("2025")) | .id' chocolatey_index.json

# Recently updated packages (last 30 days would need date comparison)
jq -r '.packages | sort_by(.published) | reverse | .[:50] | .[] | "\(.published)\t\(.id)"' chocolatey_index.json
```

### Complex Queries

```bash
# Popular CLI tools (has "cli" tag, >10k downloads)
jq -r '.packages[] | select((.tags // "" | test("cli")) and .downloadCount > 10000) | "\(.downloadCount)\t\(.id)"' chocolatey_index.json | sort -rn

# Packages by a specific owner
jq -r '.packages[] | select(.owners // "" | test("chocolatey"; "i")) | .id' chocolatey_index.json

# Generate install commands for top 10 packages
jq -r '.packages | sort_by(-.downloadCount) | .[:10] | .[] | "choco install \(.id) -y"' chocolatey_index.json
```

## Crawler Features

- **Pagination**: Uses OData `$skiptoken` to follow API pagination links
- **Rate limiting**: 2-second delay between requests
- **Checkpointing**: Saves progress after each page; resume interrupted crawls
- **Deduplication**: Handles duplicate packages across pages
- **All fields**: Extracts every available field from the API

## Resuming Interrupted Crawls

If the crawler is interrupted, simply run it again:

```bash
uv run --script crawler.py
```

It will resume from where it left off using `checkpoint.json`.

## Requirements

- Python 3.10+
- [uv](https://github.com/astral-sh/uv) (or install `requests` manually)

## License

MIT
