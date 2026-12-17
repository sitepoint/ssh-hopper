# Publishing host keys

Contents:

- [How it fits together](#how-it-fits-together)
- [Exporting](#exporting)
- [Where to put the file](#where-to-put-the-file)
- [Signing with SSH](#signing-with-ssh)
- [Signing with OpenPGP](#signing-with-openpgp)
- [Using published keys](#using-published-keys)
- [Rotating the signing key](#rotating-the-signing-key)
- [Publishing on a schedule](#publishing-on-a-schedule)

Reading host keys from consoles needs `ec2:GetConsoleOutput`, which
not everyone should have: console output can hold secrets. Instead,
someone who has it can publish the keys for everyone else.

## How it fits together

```
publisher (a person, cron job or Lambda, with ec2:GetConsoleOutput)
    ssh-hopper refresh            reads new instances' consoles
    ssh-hopper export-keys        writes keys.json
    sign it, if it will travel over plain HTTP or by hand
        │
        ▼
keys.json (+ keys.json.sig or .asc), on S3, a web server or a share
        │
        ▼
each user (no console access needed)
    ssh-hopper refresh            host_keys_url = ...
        takes keys for the instances its own credentials list,
        checking the signature first, if the source asks for one
```

A published file can only supply keys. Keys for instance IDs that the
user's own `DescribeInstances` didn't return are ignored, so whoever
controls the file can't add hosts, names or SSH directives.

## Exporting

After a `refresh`, write every known key of the sources chosen:

```bash
ssh-hopper refresh -S prod
ssh-hopper export-keys -S prod -o keys.json            # JSON
ssh-hopper export-keys -S prod --format toml -o keys.toml
```

```json
{
  "generated": "2026-12-17T02:00:00Z",
  "hosts": {
    "i-0123456789abcdef0": [
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA..."
    ]
  },
  "version": 1
}
```

`generated` is when it was made. Readers refuse a file older than the
one they used last, so an old copy can't be replayed to bring back keys
since replaced. Without `-o`, the file is written to standard output.

## Where to put the file

| `host_keys_url` | Who can change it | Signature |
| --- | --- | --- |
| `s3://bucket/key` | Whoever IAM lets write the object | Optional |
| `https://...` | Whoever controls the web server | Optional |
| `/path`, `~/path` or `file://...` | Whoever can write the file | Optional |
| `http://...` | Anyone on the network path | Required |

S3 is usually simplest: the publisher's role may write the object, and
users' credentials may read it (see [IAM permissions](iam.md)). The file
is read with the source's own credentials, so no extra web hosting is
needed, and nothing need be signed.

`https://` and `http://` are fetched with a 10 second timeout, and
refused if larger than 1 MiB, or if redirected to anything but
`https://`. `s3://` objects have the same size limit.

## Signing with SSH

A signature lets a file travel through places you don't trust, and
records who vouched for it. `ssh-keygen` signs any file with an SSH key,
including one on a hardware token, by hand or from a script.

1. **Make a signing key**, kept for this alone:

   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/ssh-hopper-signing -C "ssh-hopper keys"
   ```

2. **Sign** the file, in the `ssh-hopper-host-keys` namespace, which
   keeps a signature made for anything else from passing as one over
   published keys:

   ```bash
   ssh-keygen -Y sign -n ssh-hopper-host-keys \
     -f ~/.ssh/ssh-hopper-signing keys.json      # writes keys.json.sig
   ```

3. **Publish both files** side by side: `keys.json` and `keys.json.sig`.

4. **Give users an allowed signers file**, naming who may sign, for what:

   ```
   publisher@example.com namespaces="ssh-hopper-host-keys" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA...
   ```

   The last part is the contents of `~/.ssh/ssh-hopper-signing.pub`.
   Distribute this file the way you distribute anything users must
   trust: in their configuration management, or checked into a
   repository they already trust. It is the one thing that must not
   come from the same place as the keys.

5. **Check** a signature by hand, as ssh-hopper does:

   ```bash
   ssh-keygen -Y verify -f allowed_signers -I publisher@example.com \
     -n ssh-hopper-host-keys -s keys.json.sig < keys.json
   ```

## Signing with OpenPGP

For admins who already sign with GnuPG, perhaps from a smartcard:

1. **Sign** with a detached, ASCII-armoured signature:

   ```bash
   gpg --armor --detach-sign --local-user publisher@example.com keys.json
   # writes keys.json.asc
   ```

2. **Publish both files**: `keys.json` and `keys.json.asc`.

3. **Give users a keyring** of the keys allowed to sign:

   ```bash
   gpg --export publisher@example.com > ssh-hopper-signers.gpg
   ```

ssh-hopper checks the signature with `gpgv`, in an empty home of its
own, against that keyring alone, so no other key the user trusts can
vouch for the file. To check by hand:

```bash
gpgv --keyring ./ssh-hopper-signers.gpg keys.json.asc keys.json
```

## Using published keys

In each user's source:

```toml
[[source]]
name = "prod"
aws_profile = "prod"
host_keys_url = "https://keys.example.com/prod/keys.json"
host_keys_signature = "ssh"                 # or "openpgp"
host_keys_signers = "~/.config/ssh-hopper/allowed_signers"
host_keys_max_age_days = 7                  # optional
```

The signature is fetched from beside the file, with `.sig` (SSH) or
`.asc` (OpenPGP) added to its URL. A source gives one kind of signature
or none, never either, so a forger can't choose the weaker check.

At each refresh:

- An instance whose keys aren't yet known takes them from the file,
  without its console being asked.
- Where the file's keys disagree with keys already found on the
  console, neither is trusted, and you are warned.
- A file older than the last one used, or than
  `host_keys_max_age_days`, is refused. The age limit catches a
  publisher that has quietly stopped publishing.
- A file that can't be fetched, parsed or verified is ignored, with a
  warning, and the source falls back to its consoles, if it may read
  them.

## Rotating the signing key

1. Make the new key, and add it to the allowed signers file (or
   keyring) beside the old one.
2. Give users the new file, and wait until they all have it.
3. Sign with the new key from then on.
4. Remove the old key from the allowed signers file, and give users
   that.

If the signing key is lost or exposed, remove it from the allowed
signers file at once: a file it signed is refused from then on.

## Publishing on a schedule

A publisher needs to run soon after instances launch, before their
first reboot clears the keys from their consoles. Every five or ten
minutes suits most fleets, and costs little: only consoles of new
instances are read, and only until they are known (see
[Host keys](host-keys.md#asking-aws-no-more-than-needed)).

A systemd timer, as the user that owns the configuration:

```ini
# ~/.config/systemd/user/ssh-hopper-publish.service
[Unit]
Description=Publish host keys with ssh-hopper

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'ssh-hopper refresh -S prod && \
  ssh-hopper export-keys -S prod -o %h/keys.json && \
  aws --profile publisher s3 cp %h/keys.json s3://example-keys/prod/keys.json'
```

```ini
# ~/.config/systemd/user/ssh-hopper-publish.timer
[Unit]
Description=Publish host keys every ten minutes

[Timer]
OnCalendar=*:0/10
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
systemctl --user enable --now ssh-hopper-publish.timer
```

Or from cron:

```
*/10 * * * * ssh-hopper refresh -S prod && ssh-hopper export-keys -S prod -o "$HOME/keys.json" && aws s3 cp "$HOME/keys.json" s3://example-keys/prod/keys.json
```

To sign as well, add `ssh-keygen -Y sign` and upload the `.sig` beside
it. A key that signs unattended must be kept on the machine that runs
the job, so S3 with IAM, which needs no key at all, is often the better
choice for automation, with signing kept for files handled by people.
