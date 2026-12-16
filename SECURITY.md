# Security

Please report security or privacy problems through [GitHub private reporting](https://github.com/Knowasiak/alumnider/security/advisories/new), not in a public issue.

Good examples: a way to get past the contact rule, script injection in the HTML report, or formula injection in the CSV.

The latest release is the only supported version. The scripts send requests to Wikidata, Wikipedia, ROR, ORCID and GitHub, to the websites of the university, of employers and of the people listed, and to a search service if you set a key. They have no telemetry. Keys are read from environment variables and are never saved. Web answers are cached for 7 days in `~/.cache/alumnider`, in a folder only you can read.
