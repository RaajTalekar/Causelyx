# HTTPie max-redirects bug demo (focused reproduction)

This dashboard-ready, minimal reproduction is based on HTTPie's real historical `--max-redirects` bug. In the original HTTPie repair, the configured limit needed to be copied to the Requests session before sending the request. Upstream commit `e18b609ef7d867d6efa0efe42c832be5e0d09338` added that assignment in `httpie/client.py` and adjusted the regression test.

This folder keeps the faulty behavior and a focused test, using a tiny session test double so it runs without installing HTTPie or making a network request. It is a reproduction, not the complete HTTPie repository.

## Use it in the Causelyx panel

1. From the Causelyx project folder, start the panel with `venv/bin/python -m causelyx serve`.
2. Select **My repository**.
3. Enter this folder path:

   `/Users/raajtalekar/Desktop/causelyx/demo/httpie-max-redirects-real-bug`

4. Paste this bug report:

   > HTTPie accepts a --max-redirects option, but the requested limit is ignored and the default redirect limit is used. Apply the user's configured limit to the request session before sending the request.

5. Set the model to `qwen2.5-coder:14b`, set repair attempts to 5, enable failing-test evidence, and run Causelyx.

Causelyx runs in a temporary copy. A green verified result means its patch passed the regression test; the demo folder stays unchanged unless you choose to apply the patch.
