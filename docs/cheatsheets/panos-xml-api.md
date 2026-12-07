# PAN-OS XML API cheat sheet

Base: `https://<fw-or-panorama>/api/`. Send the key in the **`X-PAN-KEY`** header, and POST
form data so keys and XML stay out of URLs. Every response is
`<response status="success|error" code="N">`.

## Key

```bash
curl -s -X POST https://192.0.2.10/api/ --data-urlencode type=keygen \
  --data-urlencode user=svc-automation --data-urlencode password="$PW"
# <response status="success"><result><key>LUFRPT...</key></result></response>
```

## Common xpaths

| Thing | xpath |
|---|---|
| vsys1 root (firewall) | `/config/devices/entry[@name='localhost.localdomain']/vsys/entry[@name='vsys1']` |
| addresses (vsys) | `…/vsys/entry[@name='vsys1']/address` |
| security rules (vsys) | `…/vsys/entry[@name='vsys1']/rulebase/security/rules` |
| shared objects | `/config/shared/address` |
| device group | `/config/devices/entry[@name='localhost.localdomain']/device-group/entry[@name='DG-DC']` |
| DG pre-rules | `…/device-group/entry[@name='DG-DC']/pre-rulebase/security/rules` |
| template network | `…/template/entry[@name='TPL']/config/devices/entry[@name='localhost.localdomain']/network` |

## Calls

| Goal | Parameters |
|---|---|
| read candidate | `type=config&action=get&xpath=…` |
| read running | `type=config&action=show&xpath=…` |
| merge (add) | `type=config&action=set&xpath=<parent>&element=<entry name='x'>…</entry>` |
| replace | `type=config&action=edit&xpath=<…/entry[@name='x']>&element=<entry name='x'>…</entry>` |
| delete | `type=config&action=delete&xpath=<…/entry[@name='x']>` |
| move rule | `type=config&action=move&xpath=<rule>&where=before&dst=<other rule>` (`top`/`bottom`/`after`) |
| rename | `type=config&action=rename&xpath=<…>&newname=y` |
| op command | `type=op&cmd=<show><system><info/></system></show>` |
| commit (firewall/Panorama) | `type=commit&cmd=<commit></commit>` |
| partial commit (your changes) | `cmd=<commit><partial><admin><member>svc-automation</member></admin></partial></commit>` |
| push from Panorama | `type=commit&action=all&cmd=<commit-all><shared-policy><device-group><entry name="DG-DC"/></device-group></shared-policy></commit-all>` |
| job status | `type=op&cmd=<show><jobs><id>42</id></jobs></show>`: poll until `status=FIN`, then check `result=OK` |
| export config | `type=export&category=configuration` |
| revert candidate | `type=op&cmd=<revert><config></config></revert>` |
| hit counts | `type=op&cmd=<show><rule-hit-count><vsys><vsys-name><entry name='vsys1'><rule-base><entry name='security'><rules><all/></rules></entry></rule-base></entry></vsys-name></vsys></rule-hit-count></show>` |
| refresh EDL | `type=op&cmd=<request><system><external-list><refresh><type><ip><name>edl1</name></ip></type></refresh></external-list></system></request>` |
| validate without committing | `type=op&cmd=<validate><full></full></validate>`: returns a job id; poll it like a commit |
| which rule would match? | `type=op&cmd=<test><security-policy-match><from>untrust</from><to>dmz</to><source>198.51.100.7</source><destination>10.10.10.11</destination><protocol>6</protocol><destination-port>443</destination-port></security-policy-match></test>` |
| interfaces / routes | `type=op&cmd=<show><interface>all</interface></show>`, `type=op&cmd=<show><routing><route></route></routing></show>` |
| tag an IP (dynamic address groups) | `type=user-id&cmd=<uid-message><type>update</type><payload><register><entry ip="10.1.1.5"><tag><member>quarantine</member></tag></entry></register></payload></uid-message>` (`<unregister>` removes) |
| registered IPs / DAG members | `type=op&cmd=<show><object><registered-ip><all></all></registered-ip></object></show>`, `…<dynamic-address-group><all></all></dynamic-address-group>…` |
| Panorama device groups / templates | `type=op&cmd=<show><devicegroups></devicegroups></show>`, `type=op&cmd=<show><templates></templates></show>` |

**Tip:** to find the XML for any CLI command, run `debug cli on` on the firewall CLI, then the
command. It prints the XML. Or use the API browser at `https://<fw>/api` in a browser.

## Response codes you'll see

| code | Meaning |
|---|---|
| 19 / 20 | success (query/job queued / config command succeeded) |
| 1 | unknown command |
| 6 | bad xpath |
| 7 | object not present |
| 8 | object not unique |
| 10 | reference count not zero (object still in use: you can't delete it) |
| 12 | invalid object |
| 14 | operation not possible (e.g. commit while a lock is held) |
| 15 / 16 | operation denied / unauthorized (role lacks permission) |
| 17 / 18 | invalid / malformed command |
| 22 | session timed out |
| 403 | returned with HTTP 403 for invalid credentials or an invalid key |

A failed commit still returns `status="success"` when it is queued: the failure shows up in
the job (`result=FAIL`) with `<details><line>` entries such as
`rulebase -> security -> rules -> allow-db -> destination 'db-srv-99' is not a valid reference`.

The mock in `shared/lab/mocks` uses these codes for the situations it simulates. Always
check `status` first. The code alone isn't enough, since several codes appear with `status="success"`.
