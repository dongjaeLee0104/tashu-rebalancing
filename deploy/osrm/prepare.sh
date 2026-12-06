#!/usr/bin/env bash
# 길찾기 엔진(OSRM)용 대전 주변 도로 데이터 준비 — 서버에서 한 번 (도로를 새로 반영할 때만 다시)
#   cd ~/tashu-rebalancing/deploy/osrm && bash prepare.sh && cd .. && docker compose up -d
# 1) 대한민국 OpenStreetMap 받기  2) 대전 주변만 자르기 (osmium)  3) 자동차 경로용으로 미리 계산 (OSRM MLD)
set -euo pipefail
cd "$(dirname "$0")"
IMG=ghcr.io/project-osrm/osrm-backend:latest
BBOX=127.15,36.10,127.65,36.60   # 서,남,동,북 (대전 + 둘레)
[ -f south-korea.osm.pbf ] || curl -fL -o south-korea.osm.pbf https://download.geofabrik.de/asia/south-korea-latest.osm.pbf
command -v osmium >/dev/null || sudo apt-get install -y -qq osmium-tool
osmium extract -s simple -b "$BBOX" south-korea.osm.pbf -o daejeon.osm.pbf --overwrite
sudo docker run --rm -v "$PWD:/data" "$IMG" osrm-extract -p /opt/car.lua /data/daejeon.osm.pbf
sudo docker run --rm -v "$PWD:/data" "$IMG" osrm-partition /data/daejeon.osrm
sudo docker run --rm -v "$PWD:/data" "$IMG" osrm-customize /data/daejeon.osrm
rm -f south-korea.osm.pbf
echo "준비 완료: $(du -sh . | cut -f1)"
