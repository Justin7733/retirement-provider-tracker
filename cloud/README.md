# Keeping the raw files in AWS S3

You need your own AWS account. This ran on a real one on December 23, 2026; the automatic tests use a simulated AWS.

1. Sign in to AWS. In **CloudFormation** choose *Create stack*, upload `bucket.yml`, and name it `plan-tracker`.
   It makes a private, encrypted bucket that keeps old versions, and one access policy.
2. When it finishes, copy **BucketName** from the *Outputs* tab.
3. In **IAM**, create a user for the pipeline and attach the policy the stack made. It may list, read and add
   files under `form5500/`, and nothing else: it cannot delete.
4. Install the AWS command line tool and run `aws configure` with that user's key. Never put the key in this folder.
5. In this project's folder:

       python -m venv .venv
       .venv\Scripts\python -m pip install -r requirements.txt
       .\run --bucket YOUR-BUCKET-NAME

Run it twice: the first run says `uploaded`, the second says `unchanged`.

The files total about 107 MB. Check AWS's current S3 prices, and set a budget alert before you start.
Deleting the stack keeps the bucket on purpose; empty and delete the bucket yourself to stop storage charges.
