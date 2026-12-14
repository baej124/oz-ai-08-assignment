Docker는 기존의 virtual machine보다 훨씬 가벼움 : Docker에는 Container라는 개념이 존재하는데, Container는 응용과 응용 프로그램을 구동하는 환경을 의미하며, ‘Host OS’로부터 격리한 공간을 말합니다.

Container를 사용하면 어느 운영체제나 어느 환경에서든 Docker만 깔려 있으면 똑같은 실행 환경을 구축할 수 있습니다.

Host OS의 운영체제의 핵심부(Kernel)을 그대로 사용하는 방식으로 지원하기 때문에 성능저하와 오버헤드가 적습니다.

빠른 설치 : 응용 프로그램의 이미지만 있다면 다운로드(pull) 기능을 이용해 쉽고 빠르게 설치 가능합니다.

응용 프로그램 이식성 : 호스트 OS나 플랫폼 버전에 상관없이 응용 프로그램과 설치 파일들을 사용 가능합니다.

쉬운 버전 제어 : Container 버전 제어가 쉽습니다.

쉬운 유지 관리 : Dependency에 관한 문제들을 관리하는 것이 쉽습니다.

FastAPI 서버와 Inference Worker 사이를 연결해 줄 중간 매개체가 필요합니다.
요구 조건: 비동기 처리, 대기열(Queue), Pub/Sub 같은 메시징 패턴을 지원합니다.

Redis = 메모리 기반의 빠른 데이터 저장소, Queue, Pub/Sub 같은 메시징 패턴을 지원합니다.

dockerignore 생성 = Docker 이미지 빌드할 때 포함하지 않을 파일/폴더를 지정하는 설정 파일, 모델 파일은 크기 때문에 Docker 이미지에 직접 포함하지 않고, 볼륨으로 연결합니다.
$ echo "models/" >> .dockerignore

$ docker compose down = 실행중인 모든 컨테이너 중지 + 삭제
$ docker compose up -d = 재시작
sqlalchemy.exc.ProgrammingError: (pymysql.err.ProgrammingError) (1146, "Table 'app_db.test' doesn't exist")
= Docker Compose 종료시, 컨테이너가 삭제되며 내부에 저장된 데이터도 함께 삭제

데이터를 유지하고 싶다면 도커 볼륨을 사용하는게 좋습니다.
컨테이너 내부가 아니라 외부 저장소에 데이터 디렉토리를 연결하는 방식이라 컨테이너가 삭제되어도 데이터는 볼륨에 그대로 유지됩니다.

대부분의 LLM / Transformer 계열 모델은 내부 상태를 가집니다.
이러한 모델들은 기본적으로 동시 요청에 대해 tread-safe 하지 않습니다. 여러 요청이 동시에 하나의 모델 인스턴스를 사용하면 내부 상태를 공유하는데 공유된 상태가 동시에 수정되면서 race condition이 발생할 수 있습니다. 그결과 문맥이 섞이거나 이전 요청이 이어지는 등 잘못된 응답이 생성되게 됩니다.

FastAPI에 들어온 1번 코루틴이 llama의 추론 결과를 받을 때 까지 await(대기)하는 상태입니다. 

FastAPI는 추론 결과를 결국에 받아와야 합니다. 그러나 대기열은 추론 결과를 저장할 수 없으므로 Pub/Sub을 활용해 저장합니다.

이렇게 FastAPI와 llama사이의 채널이 열리면 listen 상태에 있던 FastAPI가 추론 결과를 받아 클라이언트에게 줍니다. 이처럼 llama 와 같은 모델이 FastAPI에 추론 결과를 보내주는 것이 publish과정입니다.

Queue : 작업을 순서대로 쌓아두고 하나씩 처리하기 위한 구조
FastAPI 서버와 Inference Worker 사이를 연결해 줄 중간 매개체가 필요
요구 조건: 비동기 처리, 대기열(Queue), Pub/Sub 같은 메시징 패턴 지원

Docker는 Container 기술을 사용하여 어플리케이션에 필요한 환경을 구축하고, 테스트 및 배포를 할 수 있게 해주는 플랫폼이다.

기존에 사용했던 Virtual Machine 처럼 사용자의 로컬 환경과 독립된 새로운 환경을 만들어주는 도구라고 볼 수 있다.

가상 머신 위에 운영체제를 설치해주는 도구로는 VMWare(@Broadcom), Virtual Box(@Oracle) 같은 프로그램이 있다.

Docker의 경우, 운영체제가 호스트 컴퓨터에 실제로 설치되지 않기 때문에, 독립된 환경에서 돌아가며, 가상머신을 여러 개 돌렸을 때도 메모리 점유율, 성능 면에서 효율적이다.

