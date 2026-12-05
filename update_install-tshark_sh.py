from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

from packaging import version

PROJECT_API = 'https://gitlab.com/api/v4/projects/wireshark%2Fwireshark'
RELEASE_TAG = re.compile(r'v[0-9]+\.[0-9]+\.[0-9]+')
TSHARK_PACKAGE = re.compile(
    r'^[ \t]*wget[ \t]+\S*/tshark_([0-9]+\.[0-9]+\.[0-9]+)_amd64\.deb[ \t]*$',
    re.MULTILINE,
)
SH_TEMPLATE = """#!/bin/sh
set -eu

dir_debs="$(mktemp -d)"
(
  cd "$dir_debs"

  # picked from latest Ubuntu APT Package: https://gitlab.com/wireshark/wireshark/-/pipelines?page=1&scope=tags&status=success
  wget https://gitlab.com/wireshark/wireshark/-/jobs/{job_id}/artifacts/raw/ubuntu-packages/libwireshark-data_{version_str}_all.deb
  wget https://gitlab.com/wireshark/wireshark/-/jobs/{job_id}/artifacts/raw/ubuntu-packages/libwsutil17_{version_str}_amd64.deb
  wget https://gitlab.com/wireshark/wireshark/-/jobs/{job_id}/artifacts/raw/ubuntu-packages/libwiretap16_{version_str}_amd64.deb
  wget https://gitlab.com/wireshark/wireshark/-/jobs/{job_id}/artifacts/raw/ubuntu-packages/libwireshark19_{version_str}_amd64.deb
  wget https://gitlab.com/wireshark/wireshark/-/jobs/{job_id}/artifacts/raw/ubuntu-packages/wireshark-common_{version_str}_amd64.deb
  wget https://gitlab.com/wireshark/wireshark/-/jobs/{job_id}/artifacts/raw/ubuntu-packages/tshark_{version_str}_amd64.deb
  echo "wireshark-common wireshark-common/install-setuid boolean true" | debconf-set-selections
  if ! (DEBIAN_FRONTEND=noninteractive dpkg -i -R . && :); then
    apt-get update
    apt-get install -y --fix-broken --no-install-recommends
    DEBIAN_FRONTEND=noninteractive dpkg -i -R .
  fi
)

rm -rf "$dir_debs"
"""

def generate_shellscript(job_id: int, version_str: str, filepath: str) -> None:
    script_path = Path(filepath)
    try:
        current_script = script_path.read_text(encoding='utf-8')
    except FileNotFoundError:
        pass
    else:
        versions = TSHARK_PACKAGE.findall(current_script)
        if len(versions) != 1:
            raise RuntimeError(f'Cannot determine the current tshark version in {filepath}')
        current_version = version.Version(versions[0])
        if version.Version(version_str) < current_version:
            print(f'Keeping tshark {current_version}: candidate {version_str} is older')
            return

    content = SH_TEMPLATE.format(
        job_id=job_id,
        version_str=version_str,
    )
    script_path.write_text(content, encoding='utf-8')
    print(f'Latest version of tshark: {version_str}')

def fetch_api(path: str) -> list[dict]:
    with urllib.request.urlopen(f'{PROJECT_API}/{path}', timeout=30) as response:
        return json.load(response)


def retrieve_jobid() -> tuple[int, str]:
    pipelines = fetch_api('pipelines?scope=tags&status=success&per_page=100')
    releases = [
        (version.Version(pipeline['ref']), pipeline['id'])
        for pipeline in pipelines
        if RELEASE_TAG.fullmatch(pipeline['ref'])
    ]
    for release, pipeline_id in sorted(releases, reverse=True):
        jobs = fetch_api(f'pipelines/{pipeline_id}/jobs?scope%5B%5D=success&per_page=100')
        for job in jobs:
            if job['name'] == 'Ubuntu APT Package' and job.get('artifacts_file'):
                return job['id'], str(release)

    raise RuntimeError('No Ubuntu APT package artifacts found in recent Wireshark release pipelines')

if __name__ == '__main__':
    job_id, version_str = retrieve_jobid()
    generate_shellscript(job_id, version_str, 'install-tshark.sh')

