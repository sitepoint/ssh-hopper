# Publishing host keys from AWS Lambda

`handler.py` is a Lambda function that publishes one account's host
keys to S3, and `template.yaml` a CloudFormation stack that runs it
every ten minutes, with a role allowed only what it needs. Users'
sources then read the keys with:

```toml
host_keys_url = "s3://example-keys/prod/keys.json"
```

and need no `ec2:GetConsoleOutput` themselves. See
[Publishing host keys](../../docs/publishing-keys.md) for the whole
picture.

## How it works

Each run, the function:

1. names every instance in the account by its ID, so every instance's
   keys are published, whatever its `Name` tag;
2. reads the consoles of instances whose keys it doesn't know yet;
3. writes `s3://<bucket>/<key>`, as `ssh-hopper export-keys` would.

Lambda keeps nothing between runs, so the function also keeps its known
hosts file in S3, as `<key>.state`. That is what stops it asking every
console again on every run.

The file is not signed. Reading it from S3, under IAM, is safe without
a signature, and a signing key kept in a Lambda function protects
little.

## Deploying

1. Build the zip, with ssh-hopper and the handler:

   ```bash
   mkdir build
   pip install --target build ssh-hopper      # or: pip install --target build .
   cp handler.py build/
   (cd build && zip -qr ../ssh-hopper-publisher.zip .)
   aws s3 cp ssh-hopper-publisher.zip s3://example-code/ssh-hopper-publisher.zip
   ```

   boto3 is in the Lambda runtime already; `pip install --no-deps` and
   a copy of ssh-hopper alone makes a smaller zip.

2. Create the bucket to publish to, if it doesn't exist, and deploy:

   ```bash
   aws cloudformation deploy \
     --stack-name ssh-hopper-publisher \
     --template-file template.yaml \
     --capabilities CAPABILITY_IAM \
     --parameter-overrides \
       Bucket=example-keys Key=prod/keys.json Regions=us-east-1,eu-west-1 \
       CodeBucket=example-code CodeKey=ssh-hopper-publisher.zip
   ```

3. Allow users to read the published object: see
   [IAM permissions](../../docs/iam.md). They need not read the
   `.state` object.

To publish several accounts, deploy the stack in each, publishing to a
key of its own.
