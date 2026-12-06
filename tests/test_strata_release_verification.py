import base64, hashlib, io, json, tarfile, unittest
from datetime import datetime, timezone
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from evo_experiments.strata_release_verification import (
    STRATA_FEED_KEY_ID, STRATA_FEED_PUBLIC_KEY_B64, STRATA_COMPONENT_ID,
    StrataVerificationError, select_q4_lite_packages, verify_q4_lite_engine_archive, verify_strata_feed,
)

def keypair():
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return private, {hashlib.sha256(public).digest()[:8].hex(): public}

def signed(payload, private, key_id):
    return json.dumps({"alg":"ed25519","key_id":key_id,
        "value":base64.b64encode(private.sign(payload)).decode()}).encode()

def feed():
    return {"schema_version":1,"feed":"strata-updates","channel":"stable","sequence":7,
        "generated_at":"2026-12-05T00:00:00Z","expires_at":"2027-01-05T00:00:00Z",
        "control":{"version":"0.1.75.0","packages":[{"platform":"linux-x86_64",
            "format":"tar.gz","url":"https://github.com/Niko1221/Strata/releases/download/v0.2.28/control.tar.gz",
            "size":10,"sha256":"a"*64,"installed_bytes":20}]},
        "shape_engines":{"packages":[{"shape":"q4_lite","version":"0.1.75.1",
            "platform":"linux-x86_64","backend":"cuda",
            "format":"tar.gz","url":"https://github.com/Niko1221/Strata/releases/download/v0.2.28/q4-lite.tar.gz",
            "size":100,"sha256":"b"*64,"manifest_sha256":"c"*64,"installed_bytes":200,
            "archs":["sm_120"],"min_driver":{"nvidia":"580.65"}}]}}

def archive(private, key_id):
    payloads={"strata":b"engine binary","lib/libstrata.so":b"library"}
    files=[{"path":n,"sha256":hashlib.sha256(b).hexdigest(),"bytes":len(b)} for n,b in payloads.items()]
    manifest={"schema_version":2,"id":STRATA_COMPONENT_ID,"name":STRATA_COMPONENT_ID,
        "shape":"q4_lite","version":"0.1.75.1","platform":"linux-x86_64","backend":"cuda","archs":["sm_120"],"min_driver":{"nvidia":"580.65"},"min_runtime":None,"build_id":None,
        "entrypoint":"strata","files":files}
    canonical=json.dumps(manifest,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
    manifest["signature"]={"alg":"ed25519","key_id":key_id,
        "value":base64.b64encode(private.sign(canonical)).decode()}
    mb=json.dumps(manifest).encode()
    out=io.BytesIO()
    with tarfile.open(fileobj=out,mode="w:gz") as tar:
        info=tarfile.TarInfo("pkg/engine-component.json"); info.size=len(mb); tar.addfile(info,io.BytesIO(mb))
        for name,data in payloads.items():
            info=tarfile.TarInfo("pkg/"+name); info.size=len(data); info.mode=0o755 if name=="strata" else 0o644; tar.addfile(info,io.BytesIO(data))
    return out.getvalue(),hashlib.sha256(mb).hexdigest()

class StrataSignedFeedTests(unittest.TestCase):
    def test_pinned_key_id_matches_published_public_key(self):
        public=base64.b64decode(STRATA_FEED_PUBLIC_KEY_B64,validate=True)
        self.assertEqual(hashlib.sha256(public).digest()[:8].hex(),STRATA_FEED_KEY_ID)

    def test_feed_signature_expiry_and_rollback(self):
        private,keys=keypair(); payload=json.dumps(feed(),separators=(",",":")).encode()
        sig=signed(payload,private,next(iter(keys))); now=datetime(2026,12,6,tzinfo=timezone.utc)
        result=verify_strata_feed(payload,sig,now=now,trusted_keys=keys)
        self.assertTrue(result["verified"]); self.assertEqual(result["sequence"],7)
        with self.assertRaisesRegex(StrataVerificationError,"exact document bytes"):
            verify_strata_feed(payload+b" ",sig,now=now,trusted_keys=keys)
        with self.assertRaisesRegex(StrataVerificationError,"older"):
            verify_strata_feed(payload,sig,now=now,minimum_sequence=8,trusted_keys=keys)
        with self.assertRaisesRegex(StrataVerificationError,"expired"):
            verify_strata_feed(payload,sig,now=datetime(2027,2,1,tzinfo=timezone.utc),trusted_keys=keys)
        with self.assertRaisesRegex(StrataVerificationError,"untrusted"):
            verify_strata_feed(payload,sig,now=now)

    def test_upstream_nullable_expiry_is_accepted_and_still_signed(self):
        private,keys=keypair(); doc=feed(); doc["expires_at"]=None
        payload=json.dumps(doc,separators=(",",":")).encode()
        result=verify_strata_feed(payload,signed(payload,private,next(iter(keys))),
            now=datetime(2026,12,6,tzinfo=timezone.utc),trusted_keys=keys)
        self.assertTrue(result["verified"])
        self.assertIsNone(result["expires_at"])

    def test_signed_feed_selects_unique_q4_lite_and_control_packages(self):
        private,keys=keypair(); payload=json.dumps(feed(),separators=(",",":")).encode()
        verified=verify_strata_feed(payload,signed(payload,private,next(iter(keys))),
            now=datetime(2026,12,6,tzinfo=timezone.utc),trusted_keys=keys)
        selected=select_q4_lite_packages(verified)
        self.assertEqual(selected["engine"]["version"],"0.1.75.1")
        self.assertEqual(selected["engine"]["archs"],["sm_120"])
        self.assertEqual(selected["control"]["version"],"0.1.75.0")
        self.assertFalse(selected["installable"])

    def test_relative_release_assets_are_bound_to_the_signed_feed_release(self):
        private,keys=keypair(); doc=feed()
        doc["shape_engines"]["packages"][0]["url"]="q4-lite.tar.gz"
        doc["control"]["packages"][0]["url"]="control.tar.gz"
        payload=json.dumps(doc).encode()
        source="https://github.com/Niko1221/Strata/releases/download/v0.2.28/strata-feed.json"
        verified=verify_strata_feed(payload,signed(payload,private,next(iter(keys))),
            now=datetime(2026,12,6,tzinfo=timezone.utc),trusted_keys=keys,source_url=source)
        selected=select_q4_lite_packages(verified)
        self.assertEqual(selected["engine"]["url"],"https://github.com/Niko1221/Strata/releases/download/v0.2.28/q4-lite.tar.gz")
        self.assertEqual(selected["control"]["url"],"https://github.com/Niko1221/Strata/releases/download/v0.2.28/control.tar.gz")

    def test_duplicate_package_and_untrusted_url_are_refused(self):
        private,keys=keypair(); doc=feed(); doc["shape_engines"]["packages"].append(dict(doc["shape_engines"]["packages"][0]))
        payload=json.dumps(doc).encode(); verified=verify_strata_feed(payload,signed(payload,private,next(iter(keys))),
            now=datetime(2026,12,6,tzinfo=timezone.utc),trusted_keys=keys)
        with self.assertRaisesRegex(StrataVerificationError,"exactly one"): select_q4_lite_packages(verified)
        doc=feed(); doc["shape_engines"]["packages"][0]["url"]="https://evil.example/file.tar.gz"
        payload=json.dumps(doc).encode(); verified=verify_strata_feed(payload,signed(payload,private,next(iter(keys))),
            now=datetime(2026,12,6,tzinfo=timezone.utc),trusted_keys=keys)
        with self.assertRaisesRegex(StrataVerificationError,"approved HTTPS"): select_q4_lite_packages(verified)

    def test_archive_manifest_signature_and_every_file_are_verified_without_extraction(self):
        private,keys=keypair(); blob,mhash=archive(private,next(iter(keys)))
        package={"component_id":STRATA_COMPONENT_ID,"version":"0.1.75.1","size_bytes":len(blob),
            "sha256":hashlib.sha256(blob).hexdigest(),"manifest_sha256":mhash,"archs":["sm_120"],
            "min_driver":{"nvidia":"580.65"},"min_runtime":None,"build_id":None,"installed_bytes":20}
        result=verify_q4_lite_engine_archive(blob,package,trusted_keys=keys)
        self.assertTrue(result["verified"]); self.assertFalse(result["archive_extracted"])
        self.assertFalse(result["installed"]); self.assertEqual(result["file_count"],2)
        with self.assertRaisesRegex(StrataVerificationError,"archive SHA-256"):
            verify_q4_lite_engine_archive(blob,dict(package,sha256="0"*64),trusted_keys=keys)

    def test_archive_traversal_and_missing_manifest_are_refused(self):
        out=io.BytesIO()
        with tarfile.open(fileobj=out,mode="w:gz") as tar:
            info=tarfile.TarInfo("../escape"); info.size=1; tar.addfile(info,io.BytesIO(b"x"))
        blob=out.getvalue()
        package={"size_bytes":len(blob),"sha256":hashlib.sha256(blob).hexdigest(),"manifest_sha256":"0"*64,"installed_bytes":100}
        with self.assertRaisesRegex(StrataVerificationError,"traversing"):
            verify_q4_lite_engine_archive(blob,package)

if __name__ == "__main__": unittest.main()
