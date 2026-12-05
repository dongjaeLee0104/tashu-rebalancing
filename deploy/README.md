# 배포 (Oracle Cloud 무료 서버)

화면과 서버를 한 컨테이너로 띄우고, Caddy 가 https 주소를 만든다. 접속하면 브라우저가 아이디·비밀번호를 묻는다.

## 1. 서버 만들기 (Oracle Cloud 콘솔)
- Compute > Instances > Create instance
  - Image: Ubuntu 24.04 (aarch64) / Shape: VM.Standard.A1.Flex, 1 OCPU, 6 GB (Always Free)
  - SSH 키: "Generate a key pair" → **private key 저장** (다시 받을 수 없음)
- 만든 서버의 Subnet > Security List > Ingress rule 추가: 0.0.0.0/0, TCP, 포트 80 / 443

## 2. 서버 준비 (ssh 로 접속해서 한 번)
```bash
sudo iptables -I INPUT 6 -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu   # 다시 접속하면 sudo 없이 docker
git clone https://github.com/dongjaeLee0104/tashu-rebalancing.git
```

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
- 무료 서버는 7일 동안 사용량이 낮으면 회수될 수 있음 → 계정을 Pay As You Go 로 바꾸면 회수 대상에서 빠짐 (무료 범위는 계속 0원)
