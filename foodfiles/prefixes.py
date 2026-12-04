"""The three-digit GS1 prefixes that name a single country, so a country's file can take the complete
products whose barcode carries that country's own prefix but are tagged elsewhere.

Written from GS1's list of GS1 Prefixes on https://www.gs1.org/standards/id-keys/company-prefix, read on
4 Dec 2026. A prefix names the member organisation that gave out the company prefix, not where a product
was made or sold, which is why it only adds products to a file and never takes one away.

Each range is (first, last, value), both ends included. `PREFIXES` gives a country's ISO 3166-1 alpha-2
code in lower case as the files use it (`gb` for the United Kingdom, `xk` for Kosovo as Open Food Facts'
taxonomy has it). `OMITTED` holds every other range of 000-999 with the reason it names no single country.
"""

SHARED = "shared by several countries"
IN_STORE = "in-store codes"
COUPONS = "coupons"
PERIODICALS_AND_BOOKS = "periodicals and books"
GS1_OWN = "GS1's own"
NOT_ASSIGNED = "not assigned"

PREFIXES = [
    (300, 379, "fr"),
    (380, 380, "bg"),
    (381, 381, "xk"),
    (383, 383, "si"),
    (385, 385, "hr"),
    (387, 387, "ba"),
    (389, 389, "me"),
    (400, 440, "de"),
    (450, 459, "jp"),
    (460, 469, "ru"),
    (470, 470, "kg"),
    (471, 471, "tw"),  # GS1 Chinese Taipei
    (474, 474, "ee"),
    (475, 475, "lv"),
    (476, 476, "az"),
    (477, 477, "lt"),
    (478, 478, "uz"),
    (479, 479, "lk"),
    (480, 480, "ph"),
    (481, 481, "by"),
    (482, 482, "ua"),
    (483, 483, "tm"),
    (484, 484, "md"),
    (485, 485, "am"),
    (486, 486, "ge"),
    (487, 487, "kz"),
    (488, 488, "tj"),
    (489, 489, "hk"),
    (490, 499, "jp"),
    (500, 509, "gb"),
    (520, 521, "gr"),
    (528, 528, "lb"),
    (529, 529, "cy"),
    (530, 530, "al"),
    (531, 531, "mk"),
    (535, 535, "mt"),
    (539, 539, "ie"),
    (560, 560, "pt"),
    (569, 569, "is"),
    (570, 579, "dk"),
    (590, 590, "pl"),
    (594, 594, "ro"),
    (599, 599, "hu"),
    (600, 601, "za"),
    (603, 603, "gh"),
    (604, 604, "sn"),
    (605, 605, "ug"),
    (606, 606, "ao"),
    (607, 607, "om"),
    (608, 608, "bh"),
    (609, 609, "mu"),
    (611, 611, "ma"),
    (613, 613, "dz"),
    (615, 615, "ng"),
    (616, 616, "ke"),
    (617, 617, "cm"),
    (618, 618, "ci"),
    (619, 619, "tn"),
    (620, 620, "tz"),
    (621, 621, "sy"),
    (622, 622, "eg"),
    (624, 624, "ly"),
    (625, 625, "jo"),
    (626, 626, "ir"),
    (627, 627, "kw"),
    (628, 628, "sa"),
    (629, 629, "ae"),
    (630, 630, "qa"),
    (631, 631, "na"),
    (632, 632, "rw"),
    (640, 649, "fi"),
    (680, 681, "cn"),
    (690, 699, "cn"),
    (700, 709, "no"),
    (729, 729, "il"),
    (730, 739, "se"),
    (740, 740, "gt"),
    (741, 741, "sv"),
    (742, 742, "hn"),
    (743, 743, "ni"),
    (744, 744, "cr"),
    (745, 745, "pa"),
    (746, 746, "do"),
    (750, 750, "mx"),
    (754, 755, "ca"),
    (759, 759, "ve"),
    (760, 769, "ch"),
    (770, 771, "co"),
    (773, 773, "uy"),
    (775, 775, "pe"),
    (777, 777, "bo"),
    (778, 779, "ar"),
    (780, 780, "cl"),
    (784, 784, "py"),
    (786, 786, "ec"),
    (789, 790, "br"),
    (800, 839, "it"),
    (840, 849, "es"),
    (850, 850, "cu"),
    (858, 858, "sk"),
    (859, 859, "cz"),
    (860, 860, "rs"),
    (865, 865, "mn"),
    (867, 867, "kp"),
    (868, 869, "tr"),
    (870, 879, "nl"),
    (880, 881, "kr"),
    (883, 883, "mm"),
    (884, 884, "kh"),
    (885, 885, "th"),
    (887, 887, "la"),
    (888, 888, "sg"),
    (890, 890, "in"),
    (893, 893, "vn"),
    (896, 896, "pk"),
    (899, 899, "id"),
    (900, 919, "at"),
    (930, 939, "au"),
    (940, 949, "nz"),
    (955, 955, "my"),
    (958, 958, "mo"),
]

# GS1 lists 610, 614, 623, 758 and 894 as "managed by GS1 Global Office for future MO", 050-059 as GS1 US's
# reserve, and says every prefix it doesn't list is reserved for future use: all of them are "not assigned".
OMITTED = [
    # GS1 US gives these out to companies in the United States and, as UPC numbers, in Canada. 000 also
    # holds a company's own restricted numbers and the space kept free of GTIN-8.
    (0, 19, SHARED),
    (20, 29, IN_STORE),
    (30, 39, SHARED),
    (40, 49, IN_STORE),
    (50, 59, NOT_ASSIGNED),
    (60, 139, SHARED),
    (140, 199, NOT_ASSIGNED),
    (200, 299, IN_STORE),
    (382, 382, NOT_ASSIGNED),
    (384, 384, NOT_ASSIGNED),
    (386, 386, NOT_ASSIGNED),
    (388, 388, NOT_ASSIGNED),
    (390, 399, NOT_ASSIGNED),
    (441, 449, NOT_ASSIGNED),
    (472, 473, NOT_ASSIGNED),
    (510, 519, NOT_ASSIGNED),
    (522, 527, NOT_ASSIGNED),
    (532, 534, NOT_ASSIGNED),
    (536, 538, NOT_ASSIGNED),
    (540, 549, SHARED),  # GS1 Belgium & Luxembourg
    (550, 559, NOT_ASSIGNED),
    (561, 568, NOT_ASSIGNED),
    (580, 589, NOT_ASSIGNED),
    (591, 593, NOT_ASSIGNED),
    (595, 598, NOT_ASSIGNED),
    (602, 602, NOT_ASSIGNED),
    (610, 610, NOT_ASSIGNED),
    (612, 612, NOT_ASSIGNED),
    (614, 614, NOT_ASSIGNED),
    (623, 623, NOT_ASSIGNED),
    (633, 639, NOT_ASSIGNED),
    (650, 679, NOT_ASSIGNED),
    (682, 689, NOT_ASSIGNED),
    (710, 728, NOT_ASSIGNED),
    (747, 749, NOT_ASSIGNED),
    (751, 753, NOT_ASSIGNED),
    (756, 758, NOT_ASSIGNED),
    (772, 772, NOT_ASSIGNED),
    (774, 774, NOT_ASSIGNED),
    (776, 776, NOT_ASSIGNED),
    (781, 783, NOT_ASSIGNED),
    (785, 785, NOT_ASSIGNED),
    (787, 788, NOT_ASSIGNED),
    (791, 799, NOT_ASSIGNED),
    (851, 857, NOT_ASSIGNED),
    (861, 864, NOT_ASSIGNED),
    (866, 866, NOT_ASSIGNED),
    (882, 882, NOT_ASSIGNED),
    (886, 886, NOT_ASSIGNED),
    (889, 889, NOT_ASSIGNED),
    (891, 892, NOT_ASSIGNED),
    (894, 895, NOT_ASSIGNED),
    (897, 898, NOT_ASSIGNED),
    (920, 929, NOT_ASSIGNED),
    (950, 952, GS1_OWN),  # GS1 Global Office, General Manager Numbers, demonstrations and examples
    (953, 954, NOT_ASSIGNED),
    (956, 957, NOT_ASSIGNED),
    (959, 959, NOT_ASSIGNED),
    (960, 969, GS1_OWN),  # GTIN-8, given on to GS1 UK and GS1 Poland for 8-digit codes only
    (970, 976, NOT_ASSIGNED),
    (977, 979, PERIODICALS_AND_BOOKS),  # ISSN 977, ISBN 978-979
    (980, 980, IN_STORE),  # refund receipts
    (981, 983, COUPONS),  # for common currency areas
    (984, 989, NOT_ASSIGNED),
    (990, 999, COUPONS),
]

_COUNTRY = {prefix: code for first, last, code in PREFIXES for prefix in range(first, last + 1)}


def country_of(barcode):
    """The country named by a 13-digit barcode's first three digits; None for any other length or an
    omitted prefix."""
    if len(barcode) != 13 or not barcode.isascii() or not barcode.isdigit():
        return None
    return _COUNTRY.get(int(barcode[:3]))
