"""Tests the S3 part against a simulated AWS. Nothing leaves this computer."""
import os, sys, tempfile, unittest, warnings
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    import boto3
    from moto import mock_aws
except ImportError:
    boto3 = None

FAKE = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_DEFAULT_REGION": "us-east-1"}


@unittest.skipUnless(boto3, "needs: pip install -r requirements-dev.txt")
class Storage(unittest.TestCase):
    def test_template_is_valid_and_private(self):
        # The simulator cannot apply the privacy settings, so read them from the template itself.
        from cfnlint import decode, lint
        path = os.path.join(ROOT, "cloud", "bucket.yml")
        with open(path, encoding="utf-8") as f:
            self.assertEqual([str(e) for e in lint(f.read())], [])
        bucket = decode.decode(path)[0]["Resources"]["RawFiles"]["Properties"]
        self.assertEqual(list(bucket["PublicAccessBlockConfiguration"].values()), [True] * 4)
        self.assertEqual(bucket["VersioningConfiguration"]["Status"], "Enabled")   # old files are kept

    def test_bucket_and_upload(self):
        from cloud.storage import save
        with mock.patch.dict(os.environ, FAKE), mock_aws(), tempfile.TemporaryDirectory() as d, \
                warnings.catch_warnings():
            warnings.simplefilter("ignore")            # the simulator skips the https-only rule and says so
            cf, s3 = boto3.client("cloudformation"), boto3.client("s3")
            with open(os.path.join(ROOT, "cloud", "bucket.yml"), encoding="utf-8") as f:
                cf.create_stack(StackName="t", TemplateBody=f.read(), Capabilities=["CAPABILITY_IAM"])
            out = {o["OutputKey"]: o["OutputValue"] for o in cf.describe_stacks(StackName="t")["Stacks"][0]["Outputs"]}
            bucket = out["BucketName"]

            path = os.path.join(d, "f.zip")
            for content, expected in ((b"one", "uploaded"), (b"one", "unchanged"), (b"two!", "uploaded")):
                with open(path, "wb") as f:
                    f.write(content)
                self.assertEqual(save(bucket, path, "F_5500", 2024), expected)
            key = "form5500/2024/F_5500.zip"
            self.assertEqual(s3.get_object(Bucket=bucket, Key=key)["Body"].read(), b"two!")
            self.assertEqual(s3.head_object(Bucket=bucket, Key=key)["ServerSideEncryption"], "AES256")

            iam = boto3.client("iam")
            version = iam.get_policy(PolicyArn=out["PolicyArn"])["Policy"]["DefaultVersionId"]
            rules = iam.get_policy_version(PolicyArn=out["PolicyArn"], VersionId=version)["PolicyVersion"]["Document"]
            self.assertNotIn("Delete", str(rules))
            self.assertNotIn("s3:*", str(rules))


if __name__ == "__main__":
    unittest.main()
