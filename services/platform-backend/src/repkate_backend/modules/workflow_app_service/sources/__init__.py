"""Server-side SOURCE resolvers (INTERFACE_SPEC_V2 §4.2, phase 2).

Every resolver is a pure function over a list of `AppRecordOut` — the store
lens or the run projection has already produced the rows — so aggregates,
series and groups come out final and the browser computes nothing.
"""
