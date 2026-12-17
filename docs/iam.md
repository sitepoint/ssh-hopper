# IAM permissions

The least a source's credentials need, by what they are used for.
Replace `123456789012`, `example-keys` and the paths with your own.

## Users

To list instances, and read their consoles for host keys:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ListInstances",
      "Effect": "Allow",
      "Action": "ec2:DescribeInstances",
      "Resource": "*"
    },
    {
      "Sid": "ReadHostKeysFromConsoles",
      "Effect": "Allow",
      "Action": "ec2:GetConsoleOutput",
      "Resource": "arn:aws:ec2:*:123456789012:instance/*"
    }
  ]
}
```

`ec2:DescribeInstances` can't be limited to particular resources, so
its `Resource` is `*`. `sts:GetCallerIdentity`, used to check a
source's `aws_account_id`, needs no permission.

Console output can hold whatever an instance prints as it boots,
secrets from user data included, so you may prefer not to grant
`ec2:GetConsoleOutput` to everyone. Without it, set
`host_keys = "off"` and have someone [publish](publishing-keys.md) the
keys.

## Reading published keys from S3

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadPublishedHostKeys",
      "Effect": "Allow",
      "Action": "s3:GetObject",
      "Resource": [
        "arn:aws:s3:::example-keys/prod/keys.json",
        "arn:aws:s3:::example-keys/prod/keys.json.sig"
      ]
    }
  ]
}
```

## Publishers

What users need, with `ec2:GetConsoleOutput`, and permission to write
the published file:

```json
{
  "Sid": "PublishHostKeys",
  "Effect": "Allow",
  "Action": "s3:PutObject",
  "Resource": [
    "arn:aws:s3:::example-keys/prod/keys.json",
    "arn:aws:s3:::example-keys/prod/keys.json.sig"
  ]
}
```

Only publishers should be able to write the file: whoever can is
trusted to vouch for every key in it. Turn on S3 versioning to keep a
record of what was published when.
