# Docker Setup for AutoPromptix

이 디렉토리는 AutoPromptix의 Docker 관련 파일들을 관리합니다.

```
docker/
├── Dockerfile            # 대시보드 빌드 + Python 패키지 설치
├── docker-compose.yml    # 포트, 환경 변수, 볼륨 설정
└── docker-compose.team.yml  # 팀용 추가 설정: PostgreSQL, Redis, 로그인 필수
```

빌드에서 제외할 파일은 저장소 최상위의 `.dockerignore`가 정합니다.

## 실행

저장소 최상위 디렉토리에서 실행합니다.

```bash
cp .env.example .env    # API 키 입력 (선택 사항)
docker compose -f docker/docker-compose.yml up --build --detach
```

- 대시보드: http://127.0.0.1:8001
- API: http://127.0.0.1:8000

사용자를 추가하기 전에는 로그인이 꺼져 있으므로 이 컴퓨터에서만 접속되도록 포트를 열어 둡니다.
다른 사람과 함께 쓰거나 내 함수를 불러오는 방법은 [배포 가이드](../docs/DEPLOYMENT.md)를 참고하세요.

## 자주 쓰는 명령

```bash
# 상태와 로그
docker compose -f docker/docker-compose.yml ps
docker compose -f docker/docker-compose.yml logs --follow

# 중지 (데이터는 볼륨에 남습니다)
docker compose -f docker/docker-compose.yml down
```

## 문제 해결

- **Docker에 연결할 수 없음**: Docker Desktop이 실행 중인지 확인하세요.
- **포트 충돌**: 8000번이나 8001번을 쓰는 다른 프로그램을 끄거나, `docker-compose.yml`의
  `ports`에서 가운데 숫자를 바꾸세요. 예: `"127.0.0.1:9001:8001"`
