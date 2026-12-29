"""Public content for the CrimeWatch SA site.

Every figure row carries a fact label from the MediaWatch SA methodology and at
least one source id from SOURCES. The site builder refuses to build if a label
is not one of the five, a source id is unknown, or a row has no source.

Content rules (owner rules of 30 November and 2 December 2026, as amended by the
owner on 10 December 2026, and the owner's decision of 15 December 2026 to keep
the 10 December public-figure exemption; RFC-021): the site reports on
reporting already in the public domain. Names and general locations already
published by a cited outlet may be used, with the source link and a fact label,
subject to the following.
- Everyone who is accused, arrested or granted bail is shown only by initials or
  a description (for example \"a man, 34\"), unless they are a public figure such
  as a politician or an official. Copied source headlines that name an accused
  politician or official stay as published. Junior police officers are not
  public figures and stay initials or description only. A charge, an arrest or
  bail is not proof of guilt.
- Public figures such as politicians and officials, and official police and
  media accounts, can be named in their public role.
- Convicted people may be named, unless that could identify a child victim.
- Adults who have died may be named. Child victims, including children who died,
  are never named and their school is never given; only the article is linked.
- Children, home addresses and family members stay redacted. Organised-crime
  figures are not named. No incident-level farm-attack lists. Places go no finer
  than a town or police station.
- Source links are always kept and never dropped. Where an item is about a
  private person, an accused person, a child or a child who has died, our link
  text is the outlet and a date only, and the link itself stays.
- The rules are applied through editorial review and independent privacy
  review, with automated checks for children's details, addresses, family
  members and places.

The /method/ page carries METHOD_LAST_REVIEWED. METHOD_FINGERPRINT is the
sha256 that pipeline/fresh_pages.py computes over that date, the labels, the
method text and SOURCES; any change to them without a new date and
fingerprint fails the build and the site gate (RFC-012).
"""

LABELS = ("Proven", "Established", "Alleged", "Disputed", "Not established")

Q2_PDF = "https://www.saps.gov.za/services/downloads/2026/2026-2027_-_2nd_Quarter_WEB.pdf"

# Reviewed source register: every link on the public site must be one of these.
SOURCES = {
    "saps_q2": ("SAPS, Police Recorded Crime Statistics, Q2 2026/27 (Jul–Sep 2026), PDF", Q2_PDF, "Official"),
    "saps_q2_xlsx": ("SAPS, Q2 2026/27 workbook (RAW Data sheet)", "https://www.saps.gov.za/services/downloads/2026/2026-2027_-_2nd_Quarter_WEB.xlsx", "Official"),
    "saps_q1": ("SAPS, Q1 2026/27 (Apr–Jun 2026), PowerPoint", "https://www.saps.gov.za/services/downloads/2026/2026-2027_-_1st_Quarter_WEB.pptx", "Official"),
    "saps_q1_xlsm": ("SAPS, Q1 2026/27 workbook", "https://www.saps.gov.za/services/downloads/2026/2026-2027_-_1st_Quarter_WEB.xlsm", "Official"),
    "saps_q2_2025": ("SAPS, Q2 2025/26 (Jul–Sep 2025), PDF", "https://www.saps.gov.za/services/downloads/2025/2025-2026_-_2nd_Quarter_WEB.pdf", "Official"),
    "saps_ar_brief": ("SAPS 2025/26 annual-report briefing to Parliament, 22 Oct 2026 (PMG)", "https://static.pmg.org.za/261022SAPS_PRESENTATION_FOR_THE_SELECT_COMMIITTEE.pdf", "Official"),
    "saps_ar": ("SAPS Annual Report 2025/26 (PMG copy)", "https://static.pmg.org.za/29_Sept_Full_Annual_Report_2025_26_compressed.pdf", "Official"),
    "npa_ar": ("NPA Annual Report 2025/26 (PMG copy; the NPA URL returned HTTP 403)", "https://pmg.org.za/files/NPA-Annual_Report_2026.pdf", "Official"),
    "nw6904": ("Written reply NW6904, NPA conviction rates, 5 Jan 2026", "https://pmg.org.za/committee-question/35378/", "Official (parliamentary)"),
    "nw4573": ("Written reply NW4573, 10111 call centres, 9 Nov 2026", "https://pmg.org.za/committee-question/41697/", "Official (parliamentary)"),
    "nw6024": ("Written reply NW6024, police-station condition, 14 Nov 2025", "https://pmg.org.za/committee-question/34030/", "Official (parliamentary)"),
    "nw2957": ("Written reply NW2957, rural-community murders", "https://pmg.org.za/committee-question/32650/", "Official (parliamentary)"),
    "nw1027": ("Written reply NW1027, rural-community murders update", "https://pmg.org.za/committee-question/36460/", "Official (parliamentary)"),
    "nw4155": ("Written reply NW4155, political-killing cases", "https://pmg.org.za/committee-question/39957/", "Official (parliamentary)"),
    "gpsjs": ("Stats SA, GPSJS 2025/26 Victims of Crime (P0341)", "https://www.statssa.gov.za/publications/P0341/P03412026.pdf", "Official survey"),
    "gpsjs_media": ("Stats SA, GPSJS 2025/26 media release", "https://www.statssa.gov.za/publications/P0341/Media%20release%20_GPSJS%202025_26_29082026%20.pdf", "Official survey"),
    "dffe_wrd": ("DFFE, World Rhino Day statement, 22 Sep 2026", "https://www.gov.za/news/media-statements/forestry-fisheries-and-environment-world-rhino-day-22-sep-2026", "Official"),
    "dffe_2025": ("DFFE, ministerial statement on 2025 rhino poaching", "https://www.dffe.gov.za/mediarelease/aucamp_16%25decline_antipoaching", "Official"),
    "speech_q2": ("Gov.za, Acting Minister of Police, release of Q2 crime statistics, 20 Nov 2026", "https://www.gov.za/news/speeches/acting-minister-firoz-cachalia-release-second-quarter-crime-statistics-20-nov-2026", "Official"),
    "iol_q2": ("IOL, ‘SA records 1,600 fewer murders, but 5,590 people killed in three months’, 20 Nov 2026", "https://iol.co.za/news/crime-and-courts/2026-11-20-sa-records-1600-fewer-murders-but-5590-people-killed-in-three-months/", "News"),
    "ewn_q2": ("EWN, ‘SA continues to record decline in murders, violent crime’, 20 Nov 2026", "https://www.ewn.co.za/2026/11/20/sa-continues-to-record-decline-in-murders-violent-crime-cachalia", "News"),
    "enca_pktt": ("eNCA, political killings task teams, 20 Nov 2026", "https://www.enca.com/news-top-stories/three-provinces-three-teams-pktt-step-fight-against-political-killings", "News"),
    "gitoc": ("GI-TOC, ‘Ballots and bullets’, October 2026", "https://globalinitiative.net/wp-content/uploads/2026/10/Julian-Rademeyer-Ballots-and-bullets-Targeted-killings-and-South-Africas-2026-local-government-elections-GI-TOC-October-2026.pdf", "Civil society (research)"),
    "tlu_oct": ("TLU SA statement, 7 Oct 2026 (own register)", "https://www.tlu.co.za/plaasmoord-beklemtoon-dringende-behoefte-aan-politieke-erns-oor-landelike-veiligheid/", "Civil society"),
    "tlu_cum": ("TLU SA cumulative register PDF, Aug 2025", "https://www.tlu.co.za/wp-content/uploads/2025/08/SHORT-MURDERS-ATTACKS-STATS1990-2025-xlsx_compressed.pdf", "Civil society"),
    "afriforum_2025": ("AfriForum, Plaasmoordeverslag 2025, 21 Apr 2026 (own register)", "https://www.artikels.afriforum.co.za/wp-content/uploads/2026/04/Plaasmoordeverslag-2025-aanvalle_21-April-2026_FINAAL.pdf", "Civil society"),
    "africacheck_farm": ("Africa Check factsheet on farm-attack statistics, 2017 (method only)", "https://www.africacheck.org/fact-checks/factsheets/factsheet-statistics-farm-attacks-and-murders-south-africa", "Civil society"),
    "jewkes2002": ("Jewkes & Abrahams 2002, Social Science & Medicine 55(7) (paywalled)", "https://doi.org/10.1016/s0277-9536(01)00242-8", "Research"),
    "iss_pb72": ("ISS Policy Brief 72, November 2014 (secondary pointer only)", "https://www.files.ethz.ch/isn/185885/PolBrief72.pdf", "Research"),
    "sadhs1998": ("SADHS 1998 full report (SAMRC)", "https://www.samrc.ac.za/sites/default/files/attachments/2022-08/SADHS1998FullReport.pdf", "Official survey"),
    "war_at_home": ("Gender Links and MRC, The War at Home (Gauteng, 2010/11)", "https://www.genderlinks.org.za/uploads/files/Publications/CompleteBookWarAtHomegaurteng.pdf", "Research"),
    "rape_crisis": ("Rape Crisis Cape Town Trust, ‘The real numbers on sexual offences’", "https://rapecrisis.org.za/the-real-numbers-on-sexual-offence/", "Civil society"),
    "tracking_justice": ("Wits CALS / MRC, Tracking Justice (2008)", "https://www.wits.ac.za/cals/our-programmes/gender/rape-attrition-study/", "Research"),
    "dm_elephant": ("Daily Maverick op-ed on Kruger elephant mortality, 8 Jul 2026", "https://www.dailymaverick.co.za/article/2026-07-08-the-951-dead-elephants-in-the-kruger-park-and-a-question-everyone-should-be-asking/", "News (opinion)"),
    "methodology": ("MediaWatch SA methodology (docs/METHODOLOGY.md)", "https://github.com/GrokForum/mediawatch-sa/blob/main/docs/METHODOLOGY.md", "Method"),
    "natural_earth": ("Natural Earth admin-1 boundaries, v5.1.2 (public domain)", "https://www.naturalearthdata.com/about/terms-of-use/", "Map data"),
    "repo": ("CrimeWatch SA repository (code, data and issues)", "https://github.com/GrokForum/crimewatch-sa", "Repository"),
    "watch_directory": (
        "GrokForum Watch directory",
        "https://watch.grokforum.site/",
        "Watch directory",
    ),
    "oxpeckers": (
        "Oxpeckers, wildlife and environmental crime investigations (claims only, labelled Alleged; wildlife only. Where a story publishes a primary document, cite that document)",
        "https://oxpeckers.org/",
        "Civil society (claims; Alleged; wildlife only)",
    ),
    "wc_community_safety": (
        "Western Cape Department of Police Oversight and Community Safety (official provincial; cite SAPS first for crime counts; commentary is the provincial government's position)",
        "https://www.westerncape.gov.za/community-safety",
        "Official (provincial; SAPS cited first for counts)",
    ),
}

# ---- Home page headline figures: (value, label text, detail, fact label, [sources]) ----
HEADLINES = [
    ("5,590", "Murders recorded by SAPS, Jul–Sep 2026",
     "Down 3.5% from 5,794 (−204). 5,590 ÷ 92 days = 60.8 recorded a day (arithmetic). Official ratio 8.8 per 100,000.",
     "Proven", ["saps_q2"]),
    ("9,908", "Rapes recorded by SAPS, Jul–Sep 2026",
     "Down 2.4% from 10,154. 9,908 ÷ 92 = 107.7 recorded a day (arithmetic). Official ratio 15.5 per 100,000.",
     "Proven", ["saps_q2"]),
    ("4,934", "Kidnappings recorded by SAPS, Jul–Sep 2026",
     "Up 3.4% from 4,772. Gauteng 2,600 (52.7%, arithmetic).",
     "Proven", ["saps_q2"]),
    ("7,470", "Attempted murders recorded by SAPS, Jul–Sep 2026",
     "Up 3.0% from 7,255: this series rose while murder fell.",
     "Proven", ["saps_q2"]),
    ("23,171", "Murders recorded by SAPS, 2025/26 financial year",
     "Down 9.4% from 25,573. Rate 36.72 per 100,000. 23,171 ÷ 365 = 63.5 a day (arithmetic).",
     "Proven", ["saps_ar_brief"]),
    ("9.50%", "Murder detection rate, 2025/26",
     "SAPS-recorded detection on reported charges, against a 60% target (10.13% in 2024/25). Not a share of every murder that occurred.",
     "Proven", ["saps_ar", "saps_ar_brief"]),
]

# High-profile entries, case outcomes and the media-vs-official rows live in
# data/high_profile.json and data/media_gap.json (RFC-012), with their own
# last_checked and last_updated dates, validated by pipeline/fresh_pages.py.

METHOD_RULES = [
    "No invented numbers. Every figure links to its source. Where a figure could not be checked against a fetched source it is marked Not established.",
    "Official and civil-society figures sit side by side with period and definition, and are never added together or reconciled into one ‘true’ count.",
    "SAPS and NPA wording and statistics record what was charged, counted or classified, not what happened. SAPS quarterly figures are police-recorded crime (92 days in Jul–Sep 2026).",
    "Fact labels follow the MediaWatch SA methodology: Proven, Established, Alleged, Disputed and Not established. Media coverage observations use only that method’s driver names. A misreported statistic is a factual_error.",
    "Calculated figures (per-day equivalents, shares, rates per 100,000 not printed by SAPS) are labelled as arithmetic and show the inputs.",
    "Historical studies are not multiplied by current counts or extrapolated beyond their period.",
    "Only free public content is used to judge coverage.",
]

METHOD_POPIA = [
    "This site reports on reporting already in the public domain. Names and general locations already published by a cited outlet may be used, always with the source link and one of the five fact labels, subject to the rules that follow. Everyone who is accused, arrested or granted bail is shown only by initials or a description, for example \"a man, 34\", and never by full name, unless they are a public figure such as a politician or an official; copied source headlines that name an accused politician or official stay as published, while junior police officers are not public figures and stay initials or description only. A charge, an arrest or bail is what was alleged or ordered, not proof of guilt. People convicted by a court may be named, unless naming them could identify a child victim. Adults who have died may be named. Child victims, including children who have died, are never named and their school is never given; we only link the article. Places are given only at town or police-station level. Source links are always kept and never dropped. Where an item is about a private person, an accused person, a child or a child who has died, our link text is the outlet and a date only, and the link itself stays. These rules are applied through editorial review and independent privacy review, with automated checks for children's details, addresses, family members and places.",
    "Incidental private people stay redacted: children, home addresses and family members, including where a cited outlet named them. Where it helps, a private person is described without a name, for example “a farmer and his wife”.",
    "No identity numbers, phone numbers, email addresses or photographs of private people.",
    "We may link to an external site that itself exposes personal information. The exposure is theirs; we report, redact where this rule requires, and reference.",
    "Every fact has a reference.",
    "We may link to an external site that itself publishes personal information. We do not control other sites. If a link on this site leads to personal information that should not be public, tell us at privacy@grokforum.site and we will review the link.",
    "Public figures such as politicians and officials, and official police and media accounts, can be named in their public role.",
    "Maps and tables go no finer than a police station: province, police district and station only, never a street, farm or victim location.",
    "Incident-level farm-attack lists are not published here; the site uses official counts and civil-society register totals only.",
    "Public figures such as politicians and officials, and official police and media accounts, can be named in their public role.",
    "The focus is on victims and reducing their number. Organised-crime figures are not named.",
    "This rule applies the same way on the daily sweeps, high-profile and media-vs-official pages. A change that names a private person is not merged without independent privacy review.",
    "A privacy request can be sent to privacy@grokforum.site.",
]

CHECKS_TEXT = [
    "AI research assistants working under a human owner draft the figures and the code. Where a bot derived a number, the page says it is arithmetic from the official counts and shows the inputs.",
    "The work is checked by a researcher, by source reviewers, and by an independent critic. New sources that are not major official or news sources are reviewed by two source reviewers before they are used.",
    "An external auditor, independent of the researcher, source reviewers and independent critic, audits the published site and repo. The audit is advisory and doesn't block publishing. Findings are raised as public issues on this repository, and each one we act on is noted in the commit history with the commit that fixed it.",
]

GAPS_OPEN = [
    "Court-ready rates for murder, rape, kidnapping and rhino poaching are not published by SAPS or the NPA.",
    "Kidnapping and rhino conviction rates are not published as standalone figures.",
    "The primary paper behind “1 in 9” is paywalled, so its wording and study area are unconfirmed.",
    "Official national totals for wildlife crime other than rhino are not published.",
    "The Western Cape and Eastern Cape murder totals, and the City of Cape Town and Amathole district totals, are not reconciled in the official release.",
    "SAPS publishes no station-level series for gang-related, political or farm crime, and no official police-district boundary map was verified, so districts and stations are shown as ranked tables inside each province rather than as map shapes.",
]

# Shared watch-site privacy rules (owner GO 15 Dec 2026), published word for
# word as a numbered list on the method page under "Privacy rules".
PRIVACY_RULES = [
    "Politicians, officials and very public figures are named in their public role, with sources, even when they're accused or caught up in a scandal over public funds. The same rule applies on every site.",
    "People convicted by a court may be named.",
    "Private people who are accused, arrested or out on bail get initials or a description, like \"a man, 34\". Junior police officers count as private people here.",
    "Children are never named and their school is never given, whether they're a victim, a witness or accused, living or dead. We only link the article.",
    "Dead adults may be named the way the source names them.",
    "Places stay at town or police-station level, with no suburb, village, street, farm name or mall.",
    "Private people are never doxxed. That means no home address, phone, email, ID number, account details or family members.",
    "Source links are always kept and never dropped. If a link's address or headline breaks these rules, only our link text changes, to the outlet and date.",
    "Claims stay marked Alleged until they're proven or a court rules, and every fact has a source.",
    "Anything naming a private person gets a privacy review before it's published. Corrections and removal requests go to privacy@grokforum.site.",
]

# /method/ freshness (RFC-012). Update both in the same reviewed change as any
# edit to LABELS, METHOD_RULES, METHOD_POPIA, CHECKS_TEXT, GAPS_OPEN or SOURCES:
# set the new date, then `python3 pipeline/fresh_pages.py` prints the fingerprint.
METHOD_LAST_REVIEWED = "2026-12-29"
METHOD_FINGERPRINT = "b65ea9ec426b63817529c455b22181d6bade0dd0aad41627b75a8cbfa50588a2"
