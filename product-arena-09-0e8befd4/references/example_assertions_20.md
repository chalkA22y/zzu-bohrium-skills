# 20 example assertions (real export, agent-style run)

These 20 assertions are copied verbatim from the export produced by
`src/reproduce.py --overrides examples/agent/claims_override.example.json`
(`mode: replace`) on the open-access arXiv paper in `examples/input/paper.pdf`.
The claims are a hand-written example of the Agent decomposition pass (covering
the evidence for all five example questions), not a model-run log; every quote
was accepted by the verbatim gate and re-checked by `scripts/verify.py`
(20/20, including subject/object/relation support checks). They are examples,
not official evaluation results.

## NP-OV-0001  `IS_A`

- claim: Nanopublications are a Linked Data format for scholarly data publishing.
- subject: Nanopublications
- relation: IS_A (is a / defined as)
- object: a Linked Data format for scholarly data publishing
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "Nanopublications are a Linked Data format for scholarly data publishing"
- location: page 1, section `abstract`, paragraph `P0002`, sentence `S0002`, chars 1539-1610
- evidence type: direct; minimal_sufficient: true; confidence 0.54 (+0.05 abstract; +0.04 no quality flags)

## NP-OV-0002  `PROVIDES`

- claim: Nanopublications provide a consistent container format to attach provenance and metadata at the atomic level.
- subject: Nanopublications
- relation: PROVIDES (provides / yields)
- object: a consistent container format to attach provenance and metadata at the atomic level
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "provide a consistent container format to attach provenance and metadata at this atomic level"
- location: page 1, section `abstract`, paragraph `P0002`, sentence `S0003`, chars 1810-1902
- evidence type: direct; minimal_sufficient: true; confidence 0.54 (+0.05 abstract; +0.04 no quality flags)

## NP-OV-0003  `HAS_PROPERTY`

- claim: The datasets available in the nanopublication format are mostly from Life Science domains.
- subject: the datasets available in this format
- relation: HAS_PROPERTY (has property / contains)
- object: mostly from Life Science domains
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "the datasets that have become available in this format are mostly from Life Science domains"
- location: page 1, section `abstract`, paragraph `P0002`, sentence `S0004`, chars 1961-2052
- evidence type: direct; minimal_sufficient: true; confidence 0.54 (+0.05 abstract; +0.04 no quality flags)

## NP-OV-0004  `HAS_VALUE`

- claim: More than 10 million such nanopublications have been published.
- subject: such nanopublications
- relation: HAS_VALUE (has measured value)
- object: more than 10 million published
- qualifiers: {"measurements": ["10 m"]}
- attributed_to_study: false
- evidence quote: "More than 10 million such nanopublications have been published"
- location: page 1, section `abstract`, paragraph `P0002`, sentence `S0005`, chars 2155-2217
- evidence type: direct; minimal_sufficient: true; confidence 0.72 (+0.12 quantitative value in evidence; +0.05 abstract; +0.06 relation category 'measurement' has explicit cue; +0.04 no quality flags)

## NP-OV-0005  `ENABLES`

- claim: Provenance is a crucial aspect that enables trust in Linked Data environments.
- subject: Provenance
- relation: ENABLES (enables / allows)
- object: trust in Linked Data environments
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "Provenance has been identified as a crucial aspect to enable trust in Linked Data environments"
- location: page 1, section `introduction`, paragraph `P0003`, sentence `S0007`, chars 2581-2675
- evidence type: direct; minimal_sufficient: true; confidence 0.49 (+0.04 no quality flags)

## NP-OV-0006  `CAUSES`

- claim: Provenance has led to the now widely adopted PROV ontology.
- subject: Provenance
- relation: CAUSES (causes / leads to)
- object: the now widely adopted PROV ontology
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "has led to the now widely adopted PROV ontology [23]"
- location: page 1, section `introduction`, paragraph `P0003`, sentence `S0007`, chars 2724-2776
- evidence type: direct; minimal_sufficient: true; confidence 0.67 (+0.12 quantitative value in evidence; +0.06 relation category 'causal' has explicit cue; +0.04 no quality flags)

## NP-OV-0007  `HAS_PROPERTY`

- claim: A nanopublication consists of an atomic snippet of a formal statement.
- subject: a nanopublication
- relation: HAS_PROPERTY (has property / contains)
- object: an atomic snippet of a formal statement
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "Such a nanopublication consists of an atomic snippet of a formal statement"
- location: page 1, section `introduction`, paragraph `P0003`, sentence `S0010`, chars 3158-3232
- evidence type: direct; minimal_sufficient: true; confidence 0.49 (+0.04 no quality flags)

## NP-OV-0008  `HAS_PROPERTY`

- claim: All three nanopublication parts are represented as Linked Data in RDF.
- subject: all three nanopublication parts
- relation: HAS_PROPERTY (has property / contains)
- object: Linked Data in RDF
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "All these three parts are represented as Linked Data (in RDF)"
- location: page 1, section `introduction`, paragraph `P0003`, sentence `S0011`, chars 3542-3603
- evidence type: direct; minimal_sufficient: true; confidence 0.49 (+0.04 no quality flags)

## NP-OV-0009  `USES`

- claim: Nanopublications are implemented with named RDF graphs.
- subject: Nanopublications
- relation: USES (uses / based on)
- object: named RDF graphs
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "nanopublications are implemented with the help of named RDF graphs [8]"
- location: page 1, section `introduction`, paragraph `P0003`, sentence `S0012`, chars 3713-3783
- evidence type: direct; minimal_sufficient: true; confidence 0.61 (+0.12 quantitative value in evidence; +0.04 no quality flags)

## NP-OV-0010  `HAS_VALUE`

- claim: The dataset currently consists of more than 10 million nanopublications.
- subject: the nanopublication dataset
- relation: HAS_VALUE (has measured value)
- object: more than 10 million nanopublications
- qualifiers: {"measurements": ["10 m"]}
- attributed_to_study: false
- evidence quote: "currently consisting of more than 10 million nanopublications"
- location: page 1, section `introduction`, paragraph `P0003`, sentence `S0013`, chars 3980-4041
- evidence type: direct; minimal_sufficient: true; confidence 0.67 (+0.12 quantitative value in evidence; +0.06 relation category 'measurement' has explicit cue; +0.04 no quality flags)

## NP-OV-0011  `HAS_PROPERTY`

- claim: The nanopublications come from a variety of contributors.
- subject: the nanopublications
- relation: HAS_PROPERTY (has property / contains)
- object: a variety of contributors
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "coming from a variety of contributors"
- location: page 1, section `introduction`, paragraph `P0003`, sentence `S0013`, chars 4105-4142
- evidence type: direct; minimal_sufficient: true; confidence 0.49 (+0.04 no quality flags)

## NP-OV-0012  `HAS_VALUE`

- claim: The nanopublication collection contains 10,803,231 nanopublications in total.
- subject: the nanopublication collection
- relation: HAS_VALUE (has measured value)
- object: 10,803,231 nanopublications
- qualifiers: {"measurements": ["10,803", "231"]}
- attributed_to_study: false
- evidence quote: "consisting in total of 10 803 231 nanopublications"
- location: page 3, section `data`, paragraph `P0019`, sentence `S0063`, chars 11210-11260
- evidence type: direct; minimal_sufficient: true; confidence 0.67 (+0.12 quantitative value in evidence; +0.06 relation category 'measurement' has explicit cue; +0.04 no quality flags)

## NP-OV-0013  `HAS_VALUE`

- claim: The results of this meta-analysis were then represented in 1657 nanopublications.
- subject: the results of this meta-analysis
- relation: HAS_VALUE (has measured value)
- object: 1657 nanopublications
- qualifiers: {"measurements": ["1657"]}
- attributed_to_study: false
- evidence quote: "The results of this meta-analysis were then represented in 1657 nanopublications."
- location: page 3, section `data`, paragraph `P0019`, sentence `S0083`, chars 14966-15047
- evidence type: direct; minimal_sufficient: true; confidence 0.67 (+0.12 quantitative value in evidence; +0.06 relation category 'measurement' has explicit cue; +0.04 no quality flags)

## NP-OV-0014  `IS_A`

- claim: The Avian Diet Database is a compilation of quantitative diet data for bird species of North America.
- subject: The Avian Diet Database
- relation: IS_A (is a / defined as)
- object: a compilation of quantitative diet data for bird species of North America
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "The Avian Diet Database is a compilation of quantitative diet data for bird species of North America"
- location: page 3, section `data`, paragraph `P0019`, sentence `S0077`, chars 14096-14196
- evidence type: direct; minimal_sufficient: true; confidence 0.49 (+0.04 no quality flags)

## NP-OV-0015  `HAS_VALUE`

- claim: The decentralized publishing network currently consists of fifteen server instances in nine countries.
- subject: the decentralized publishing network
- relation: HAS_VALUE (has measured value)
- object: fifteen server instances in nine countries
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "currently consisting of fifteen server instances in nine countries"
- location: page 2, section `background`, paragraph `P0016`, sentence `S0047`, chars 8004-8070
- evidence type: direct; minimal_sufficient: true; confidence 0.55 (+0.06 relation category 'measurement' has explicit cue; +0.04 no quality flags)

## NP-OV-0016  `CONTRADICTS`

- claim: Nanopublications differ from other approaches in their exclusive focus on Linked Data.
- subject: Nanopublications
- relation: CONTRADICTS (contradicts / inconsistent)
- object: other approaches in their exclusive focus on Linked Data
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "Nanopublications differ from these approaches in their exclusive focus on Linked Data"
- location: page 3, section `related work`, paragraph `P0018`, sentence `S0062`, chars 10921-11006
- evidence type: direct; minimal_sufficient: true; confidence 0.49 (+0.04 no quality flags)

## NP-OV-0017  `HAS_VALUE`

- claim: The nanopublications comprise 378,654,287 triples in total.
- subject: the nanopublications
- relation: HAS_VALUE (has measured value)
- object: 378,654,287 triples in total
- qualifiers: {"measurements": ["378,654", "287"]}
- attributed_to_study: false
- evidence quote: "378 654 287 triples in total"
- location: page 4, section `analysis`, paragraph `P0021`, sentence `S0129`, chars 21931-21959
- evidence type: direct; minimal_sufficient: true; confidence 0.67 (+0.12 quantitative value in evidence; +0.06 relation category 'measurement' has explicit cue; +0.04 no quality flags)

## NP-OV-0018  `HAS_VALUE`

- claim: The average size of a nanopublication is 35.1 triples.
- subject: the average size of a nanopublication
- relation: HAS_VALUE (has measured value)
- object: 35.1 triples
- qualifiers: {"measurements": ["35.1"]}
- attributed_to_study: false
- evidence quote: "The average size of a nanopublication is 35.1 triples."
- location: page 4, section `analysis`, paragraph `P0021`, sentence `S0131`, chars 22209-22263
- evidence type: direct; minimal_sufficient: true; confidence 0.67 (+0.12 quantitative value in evidence; +0.06 relation category 'measurement' has explicit cue; +0.04 no quality flags)

## NP-OV-0019  `HAS_VALUE`

- claim: ORCID is the most widely adopted creator identification scheme, used in 86% of all mentions.
- subject: ORCID
- relation: HAS_VALUE (has measured value)
- object: 86% of all mentions
- qualifiers: {"measurements": ["86%"]}
- attributed_to_study: false
- evidence quote: "By far the most widely adopted identification scheme is ORCID (86% of all mentions)"
- location: page 4, section `analysis`, paragraph `P0021`, sentence `S0137`, chars 22879-22962
- evidence type: direct; minimal_sufficient: true; confidence 0.67 (+0.12 quantitative value in evidence; +0.06 relation category 'measurement' has explicit cue; +0.04 no quality flags)

## NP-OV-0020  `PROVIDES`

- claim: A complete nanopublication dump of the server network is available on Zenodo.
- subject: the server network
- relation: PROVIDES (provides / yields)
- object: a complete nanopublication dump on Zenodo
- qualifiers: {}
- attributed_to_study: false
- evidence quote: "A nanopublication dump of the complete nanopublication content of the server network is furthermore made available on Zenodo12."
- location: page 6, section `availability`, paragraph `P0025`, sentence `S0175`, chars 44111-44238
- evidence type: direct; minimal_sufficient: true; confidence 0.61 (+0.12 quantitative value in evidence; +0.04 no quality flags)
