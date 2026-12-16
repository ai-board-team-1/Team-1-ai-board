#!/usr/bin/env bash
# AWS CloudShell에서 실행: EC2 한 대를 만들고 앱을 Docker로 올릴 준비까지 한다.
# 액세스 키가 필요 없다 (CloudShell이 콘솔 로그인 권한을 그대로 쓴다).
#
#   사용법:  bash cloudshell_deploy.sh <내 공인 IP>
#   예:      bash cloudshell_deploy.sh 203.0.113.10
#            (내 IP는 브라우저에서 https://checkip.amazonaws.com 으로 확인)
#
# 비밀값(.env)은 이 스크립트에 넣지 않는다. EC2가 뜬 뒤 'EC2 Instance Connect'로 접속해 set_env.sh로 입력한다.
set -euo pipefail

MY_IP="${1:?내 공인 IP를 첫 번째 인자로 주세요 (예: 203.0.113.10)}"
REPO="${REPO:-https://github.com/ai-board-team-1/team-1-ai-board.git}"
BRANCH="${BRANCH:-eungi/feat/mcp-agent}"
NAME="${NAME:-ai-board}"
TYPE="${TYPE:-t3.small}"
REGION="$(aws configure get region || echo "${AWS_REGION:-us-east-1}")"
export AWS_REGION="$REGION"
echo "리전: $REGION / 브랜치: $BRANCH"

VPC_ID=$(aws ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId' --output text)
AMI_ID=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
         --query 'Parameter.Value' --output text)

# 보안 그룹: 80은 내 IP만, 22는 EC2 Instance Connect(브라우저 접속) 주소 대역만
SG_ID=$(aws ec2 describe-security-groups --filters Name=group-name,Values="$NAME-sg" Name=vpc-id,Values="$VPC_ID" \
        --query 'SecurityGroups[0].GroupId' --output text 2>/dev/null || true)
if [ -z "$SG_ID" ] || [ "$SG_ID" = "None" ]; then
  SG_ID=$(aws ec2 create-security-group --group-name "$NAME-sg" --description "ai-board web" \
          --vpc-id "$VPC_ID" --query GroupId --output text)
  aws ec2 authorize-security-group-ingress --group-id "$SG_ID" --protocol tcp --port 80 --cidr "$MY_IP/32"
  EIC_PL=$(aws ec2 describe-managed-prefix-lists \
           --filters Name=prefix-list-name,Values="com.amazonaws.$REGION.ec2-instance-connect" \
           --query 'PrefixLists[0].PrefixListId' --output text)
  aws ec2 authorize-security-group-ingress --group-id "$SG_ID" \
      --ip-permissions "IpProtocol=tcp,FromPort=22,ToPort=22,PrefixListIds=[{PrefixListId=$EIC_PL}]"
fi
echo "보안 그룹: $SG_ID"

# 서버가 켜질 때: Docker 설치 -> 코드 내려받기 -> .env가 생길 때까지 대기 (비밀값은 여기 없음)
USER_DATA=$(cat <<EOF
#!/bin/bash
set -e
dnf install -y docker git
systemctl enable --now docker
mkdir -p /usr/local/lib/docker/cli-plugins
curl -sSL https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64 \
     -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
# Amazon Linux 기본 buildx는 오래돼서 'compose build requires buildx 0.17.0 or later'가 난다
curl -sSL https://github.com/docker/buildx/releases/download/v0.19.3/buildx-v0.19.3.linux-amd64 \
     -o /usr/local/lib/docker/cli-plugins/docker-buildx
chmod +x /usr/local/lib/docker/cli-plugins/docker-buildx
git clone --depth 1 --branch "$BRANCH" "$REPO" /opt/ai-board
chown -R ec2-user /opt/ai-board
EOF
)

INSTANCE_ID=$(aws ec2 run-instances --image-id "$AMI_ID" --instance-type "$TYPE" \
  --security-group-ids "$SG_ID" --user-data "$USER_DATA" \
  --metadata-options HttpTokens=required \
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$NAME}]" \
  --query 'Instances[0].InstanceId' --output text)
echo "EC2 생성: $INSTANCE_ID (켜지는 중...)"
aws ec2 wait instance-running --instance-ids "$INSTANCE_ID"
PUBLIC_IP=$(aws ec2 describe-instances --instance-ids "$INSTANCE_ID" \
            --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)

cat <<MSG

완료. 다음 순서로 진행하세요.
 1) MongoDB Atlas > Network Access 에 이 서버 IP를 추가: $PUBLIC_IP/32
 2) EC2 콘솔 > 인스턴스($INSTANCE_ID) > 연결 > EC2 Instance Connect > 연결
    (서버 준비에 2~3분 걸립니다. /opt/ai-board 폴더가 보이면 준비 완료)
 3) 접속한 창에서:  bash /opt/ai-board/deploy/set_env.sh
 4) 확인:  curl http://$PUBLIC_IP/healthz   (브라우저: http://$PUBLIC_IP)
 5) 검증:  python3 governance_eval.py --url http://$PUBLIC_IP   (내 컴퓨터 또는 서버에서)

다 쓰면 지우기:  aws ec2 terminate-instances --instance-ids $INSTANCE_ID
MSG
