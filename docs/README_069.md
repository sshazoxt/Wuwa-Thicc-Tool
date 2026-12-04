# 069 — Body Naming Priority

Base: patch 068. Close Thicc Tool and extract into the repository root, replacing the included fusion.py.

Case-insensitive Body substring overrides conflicting clothing/frozen naming hints in the weighted classifier and RAW selection. Fixed components 0/1/2 remain unchanged. Other naming rules and detector weights are unchanged. RAW eligibility is not a Skin classification. ARF and Virtual Subparts algorithms remain unchanged. Existing accepted cache policy (067) is untouched; Force Analyze to test the new proposal.

Validation: Python 3.10 syntax and isolated execution of the actual candidate selection code with representative names and test regexes; full Windows analysis not run. VERSION unchanged.
