# Security

Do not put confidential drawings or credentials in an issue. Report a vulnerability privately to fsantibanez@gmail.com, with a synthetic reproduction where possible.

Treat PDFs, graph bundles and XML as untrusted data. The documented parser and graph size limits are part of the supported contract. XML validation must use pinned local resources and must not resolve arbitrary external entities or imports. An imported reviewer name is an assertion, not authenticated identity.
