# The bridge as published, with its own program swapped for one that has Jio's call fix. README.md says how the first part is built.
FROM ghcr.io/selvakn/gsm-sip-bridge@sha256:7f688598c1cbaccc431c15b47181d16cb4c6dc502453bd57b00cdff7136c5c8d
COPY --from=relay-calls-build /app/target/release/gsm-sip-bridge /usr/local/bin/gsm-sip-bridge
