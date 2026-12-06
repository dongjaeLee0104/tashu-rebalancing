# 배포 (AWS EC2 무료 플랜, Docker)

화면과 서버를 한 컨테이너로 띄우고, Caddy 가 https 주소를 만든다. 접속하면 브라우저가 아이디·비밀번호를 묻는다.

지금 쓰는 서버 (2026-12-05~): AWS 무료 플랜(크레딧 $100, 2027-06-05까지), 시드니 리전(무료 플랜은 서울 불가),
t3.small(2GB) + 스왑 2GB, Ubuntu, 주소 `https://16-178-150-239.sslip.io`

## 1. 서버 만들기 (EC2 콘솔)
- 인스턴스 시작: Ubuntu, t3.small(프리 티어), 새 키 페어(.pem), HTTP·HTTPS 허용, 스토리지 20GiB
- 학교 등 22번 포트가 막힌 네트워크라면: 콘솔 "연결 > EC2 Instance Connect" 로 들어가
  `printf 'Port 22
Port 2222
' | sudo tee -a /etc/ssh/sshd_config && sudo systemctl daemon-reload && sudo systemctl restart ssh.socket`
  실행 후 보안 그룹 **인바운드**에 TCP 2222(내 IP) 추가 → `ssh -p 2222 -i tashu.pem ubuntu@<IP>`
- 주의: 인스턴스를 중지했다 켜면 공인 IP 가 바뀐다 → deploy/.env 의 SITE_ADDRESS 를 새 IP 로 고치고 다시 up

## 2. 서버 준비 (ssh 로 접속해서 한 번)
```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu   # 다시 접속하면 sudo 없이 docker
git clone https://github.com/dongjaeLee0104/tashu-rebalancing.git
```

## 2-1. 길찾기 엔진 도로 데이터 (서버에서 한 번, 약 3분)
```bash
cd ~/tashu-rebalancing/deploy/osrm && bash prepare.sh   # 대한민국 지도 → 대전 주변만 잘라 자동차 경로용으로 계산 (78MB)
```
없으면 트럭 경로를 직선으로 그린다 (osrm 컨테이너는 계속 재시작만 함)

## 3. 모델 파일 복사 (내 컴퓨터에서)
```
scp -i <private key> backend/artifacts/live/models/* ubuntu@<서버 IP>:~/tashu-rebalancing/deploy/models/
```
(먼저 서버에서 `mkdir -p ~/tashu-rebalancing/deploy/models`)

## 4. 비밀값 넣고 실행 (서버에서)
```bash
cd ~/tashu-rebalancing/deploy
cp .env.example .env && nano .env     # 키 2개, 비밀번호, SITE_ADDRESS
docker compose up -d --build          # 처음 빌드는 몇 분
docker compose logs -f app            # "Application startup complete" 확인
```
접속: `https://<SITE_ADDRESS>` (아이디 기본 `tashu`)

## 업데이트 / 끄기
```bash
cd ~/tashu-rebalancing && git pull && cd deploy && docker compose up -d --build
docker compose down        # 끄기
```

## 주의
- 타슈 재고가 보이는 화면이라 비밀번호 없이 공개하지 않는다 (타슈 이용약관 제14조)
- AWS 콘솔에서 "플랜 업그레이드/고급 기능 활성화"를 누르지 않는다 (유료 전환 → 크레딧 소진 후 과금)
