#!/bin/zsh
# =============================================================================
# Publish the static site: PRIVATE S3 bucket + CloudFront (OAC), same pattern as aws/deploy/.
#
#   export AWS_PAGER=""
#   zsh aws/deploy_site.sh
#
# Safe to re-run: it syncs files and invalidates the CloudFront cache.
# =============================================================================
set -u
PROFILE=${AWS_PROFILE:?"Set AWS_PROFILE first, e.g. export AWS_PROFILE=my-sso-profile"}
REGION=us-east-1
ACCOUNT=$(aws sts get-caller-identity --profile $PROFILE --query Account --output text 2>/dev/null) || { echo "NOT AUTHENTICATED: aws sso login --profile $PROFILE"; exit 1; }
SITE_BUCKET=pfg-site-$ACCOUNT
HERE=${0:A:h}
SITE_DIR="${HERE:h}/site"
OUT="$HERE/out"; mkdir -p "$OUT"
A="--profile $PROFILE --region $REGION"
say() { echo "\n=== $1 ===" }

say "0. identity"
aws sts get-caller-identity $=A --output text || { echo "login first: aws sso login --profile $PROFILE"; exit 1; }

say "1. private bucket"
aws s3api create-bucket --bucket $SITE_BUCKET $=A >/dev/null 2>&1 && echo "created" || echo "(may already exist)"
aws s3api put-public-access-block --bucket $SITE_BUCKET \
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true $=A
aws s3api put-bucket-tagging --bucket $SITE_BUCKET --tagging 'TagSet=[{Key=project,Value=pet-food-fraud}]' $=A

say "2. upload"
aws s3 sync "$SITE_DIR/" "s3://$SITE_BUCKET/" --delete $=A

say "3. CloudFront"
DIST_ID=$(aws cloudfront list-distributions --profile $PROFILE --query "DistributionList.Items[?Comment=='PawfectGuard site'].Id | [0]" --output text)
if [[ "$DIST_ID" == "None" || -z "$DIST_ID" ]]; then
  OAC_ID=$(aws cloudfront create-origin-access-control \
    --origin-access-control-config "Name=pfg-oac,SigningProtocol=sigv4,SigningBehavior=always,OriginAccessControlOriginType=s3" \
    --profile $PROFILE --query 'OriginAccessControl.Id' --output text 2>/dev/null) \
    || OAC_ID=$(aws cloudfront list-origin-access-controls --profile $PROFILE --query "OriginAccessControlList.Items[?Name=='pfg-oac'].Id | [0]" --output text)
  cat > "$OUT/site-dist.json" <<JSON
{
  "CallerReference": "pfg-$(date +%s)",
  "Comment": "PawfectGuard site",
  "Enabled": true,
  "DefaultRootObject": "index.html",
  "Origins": { "Quantity": 1, "Items": [ {
    "Id": "s3-site", "DomainName": "$SITE_BUCKET.s3.$REGION.amazonaws.com",
    "S3OriginConfig": { "OriginAccessIdentity": "" }, "OriginAccessControlId": "$OAC_ID" } ] },
  "DefaultCacheBehavior": {
    "TargetOriginId": "s3-site", "ViewerProtocolPolicy": "redirect-to-https",
    "AllowedMethods": { "Quantity": 2, "Items": ["GET","HEAD"] }, "Compress": true,
    "CachePolicyId": "658327ea-f89d-4fab-a63d-7e88639e58f6" },
  "PriceClass": "PriceClass_100"
}
JSON
  DIST_JSON=$(aws cloudfront create-distribution --distribution-config file://"$OUT/site-dist.json" --profile $PROFILE) || exit 1
  DIST_ID=$(echo "$DIST_JSON" | python3 -c "import sys,json;print(json.load(sys.stdin)['Distribution']['Id'])")
  DIST_DOMAIN=$(echo "$DIST_JSON" | python3 -c "import sys,json;print(json.load(sys.stdin)['Distribution']['DomainName'])")
  cat > "$OUT/site-bucket-policy.json" <<JSON
{ "Version":"2012-10-17","Statement":[ {
  "Sid":"AllowCloudFrontRead","Effect":"Allow","Principal":{"Service":"cloudfront.amazonaws.com"},
  "Action":"s3:GetObject","Resource":"arn:aws:s3:::$SITE_BUCKET/*",
  "Condition":{"StringEquals":{"AWS:SourceArn":"arn:aws:cloudfront::$ACCOUNT:distribution/$DIST_ID"}} } ] }
JSON
  aws s3api put-bucket-policy --bucket $SITE_BUCKET --policy file://"$OUT/site-bucket-policy.json" $=A
else
  DIST_DOMAIN=$(aws cloudfront get-distribution --id $DIST_ID --profile $PROFILE --query 'Distribution.DomainName' --output text)
  aws cloudfront create-invalidation --distribution-id $DIST_ID --paths "/*" --profile $PROFILE >/dev/null && echo "cache invalidated"
fi
echo "https://$DIST_DOMAIN" | tee "$OUT/site-url.txt"
echo "First deployment takes ~5-10 minutes to go live."
