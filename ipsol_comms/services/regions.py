"""World regions for RFQ supplier selection. Every ERPNext country is in exactly one
sub-region (UN geoscheme), so picking regions never misses a country."""

SUBREGIONS = {
    'Europe - Western': ['Austria', 'Belgium', 'France', 'Germany', 'Liechtenstein', 'Luxembourg', 'Monaco', 'Netherlands', 'Switzerland'],
    'Europe - Northern': ['Denmark', 'Estonia', 'Faroe Islands', 'Finland', 'Guernsey', 'Iceland', 'Ireland', 'Isle of Man', 'Jersey', 'Latvia', 'Lithuania', 'Norway', 'Svalbard and Jan Mayen', 'Sweden', 'United Kingdom', 'Åland Islands'],
    'Europe - Southern': ['Albania', 'Andorra', 'Bosnia and Herzegovina', 'Croatia', 'Gibraltar', 'Greece', 'Holy See (Vatican City State)', 'Italy', 'Kosovo', 'Macedonia', 'Malta', 'Montenegro', 'Portugal', 'San Marino', 'Serbia', 'Slovenia', 'Spain'],
    'Europe - Eastern': ['Belarus', 'Bulgaria', 'Czech Republic', 'Hungary', 'Moldova, Republic of', 'Poland', 'Romania', 'Russian Federation', 'Slovakia', 'Ukraine'],
    'Asia - East (China, Japan, Korea)': ['China', 'Hong Kong', 'Japan', 'Korea, Democratic Peoples Republic of', 'Korea, Republic of', 'Macao', 'Mongolia', 'Taiwan'],
    'Asia - South East': ['Brunei Darussalam', 'Cambodia', 'Indonesia', 'Lao Peoples Democratic Republic', 'Malaysia', 'Myanmar', 'Philippines', 'Singapore', 'Thailand', 'Timor-Leste', 'Vietnam'],
    'Asia - South (India, Pakistan)': ['Afghanistan', 'Bangladesh', 'Bhutan', 'India', 'Iran', 'Maldives', 'Nepal', 'Pakistan', 'Sri Lanka'],
    'Asia - Central': ['Kazakhstan', 'Kyrgyzstan', 'Tajikistan', 'Turkmenistan', 'Uzbekistan'],
    'Middle East & GCC': ['Armenia', 'Azerbaijan', 'Bahrain', 'Cyprus', 'Georgia', 'Iraq', 'Israel', 'Jordan', 'Kuwait', 'Lebanon', 'Oman', 'Palestinian Territory, Occupied', 'Qatar', 'Saudi Arabia', 'Syria', 'Turkey', 'Türkiye', 'United Arab Emirates', 'Yemen'],
    'Africa - North': ['Algeria', 'Egypt', 'Libya', 'Morocco', 'Sudan', 'Tunisia', 'Western Sahara'],
    'Africa - West': ['Benin', 'Burkina Faso', 'Cape Verde', 'Gambia', 'Ghana', 'Guinea', 'Guinea-Bissau', 'Ivory Coast', 'Liberia', 'Mali', 'Mauritania', 'Niger', 'Nigeria', 'Saint Helena, Ascension and Tristan da Cunha', 'Senegal', 'Sierra Leone', 'Togo'],
    'Africa - East': ['British Indian Ocean Territory', 'Burundi', 'Comoros', 'Djibouti', 'Eritrea', 'Ethiopia', 'French Southern Territories', 'Kenya', 'Madagascar', 'Malawi', 'Mauritius', 'Mayotte', 'Mozambique', 'Rwanda', 'Réunion', 'Seychelles', 'Somalia', 'South Sudan', 'Tanzania', 'Uganda', 'Zambia', 'Zimbabwe'],
    'Africa - Central': ['Angola', 'Cameroon', 'Central African Republic', 'Chad', 'Congo', 'Congo, The Democratic Republic of the', 'Equatorial Guinea', 'Gabon', 'Sao Tome and Principe'],
    'Africa - Southern': ['Botswana', 'Lesotho', 'Namibia', 'South Africa', 'Swaziland'],
    'North America (USA, Canada, Mexico)': ['Bermuda', 'Canada', 'Greenland', 'Mexico', 'Saint Pierre and Miquelon', 'United States', 'United States Minor Outlying Islands'],
    'Central America & Caribbean': ['Anguilla', 'Antigua and Barbuda', 'Aruba', 'Bahamas', 'Barbados', 'Belize', 'Bonaire, Sint Eustatius and Saba', 'Cayman Islands', 'Costa Rica', 'Cuba', 'Curaçao', 'Dominica', 'Dominican Republic', 'El Salvador', 'Grenada', 'Guadeloupe', 'Guatemala', 'Haiti', 'Honduras', 'Jamaica', 'Martinique', 'Montserrat', 'Nicaragua', 'Panama', 'Puerto Rico', 'Saint Barthélemy', 'Saint Kitts and Nevis', 'Saint Lucia', 'Saint Martin (French part)', 'Saint Vincent and the Grenadines', 'Sint Maarten (Dutch part)', 'Trinidad and Tobago', 'Turks and Caicos Islands', 'Virgin Islands, British', 'Virgin Islands, U.S.'],
    'South America': ['Argentina', 'Bolivia, Plurinational State of', 'Bouvet Island', 'Brazil', 'Chile', 'Colombia', 'Ecuador', 'Falkland Islands (Malvinas)', 'French Guiana', 'Guyana', 'Paraguay', 'Peru', 'South Georgia and the South Sandwich Islands', 'Suriname', 'Uruguay', 'Venezuela, Bolivarian Republic of'],
    'Oceania (Australia, NZ, Pacific)': ['American Samoa', 'Antarctica', 'Australia', 'Christmas Island', 'Cocos (Keeling) Islands', 'Cook Islands', 'Fiji', 'French Polynesia', 'Guam', 'Heard Island and McDonald Islands', 'Kiribati', 'Marshall Islands', 'Micronesia, Federated States of', 'Nauru', 'New Caledonia', 'New Zealand', 'Niue', 'Norfolk Island', 'Northern Mariana Islands', 'Palau', 'Papua New Guinea', 'Pitcairn', 'Samoa', 'Solomon Islands', 'Tokelau', 'Tonga', 'Tuvalu', 'Vanuatu', 'Wallis and Futuna'],
}

CONTINENTS = {
    'Europe (all)': ['Europe - Western', 'Europe - Northern', 'Europe - Southern', 'Europe - Eastern'],
    'Asia (all, incl. Middle East)': ['Asia - East (China, Japan, Korea)', 'Asia - South East', 'Asia - South (India, Pakistan)', 'Asia - Central', 'Middle East & GCC'],
    'Africa (all)': ['Africa - North', 'Africa - West', 'Africa - East', 'Africa - Central', 'Africa - Southern'],
    'Americas (all)': ['North America (USA, Canada, Mexico)', 'Central America & Caribbean', 'South America'],
}

SHORTCUTS = {
    "China only": ["China", "Hong Kong"],
    "GCC only (UAE, Saudi, Qatar, Kuwait, Oman, Bahrain)": ["United Arab Emirates", "Saudi Arabia", "Qatar", "Kuwait", "Oman", "Bahrain"],
    "Turkey only": ["Turkey", "Türkiye"],
}


def countries_of(region):
    """Countries of one pick: "Whole World", a continent, a sub-region or a shortcut."""
    if region == "Whole World":
        return [c for v in SUBREGIONS.values() for c in v]
    if region in CONTINENTS:
        return [c for s in CONTINENTS[region] for c in SUBREGIONS[s]]
    return list(SUBREGIONS.get(region) or SHORTCUTS.get(region) or [])


def all_picks():
    return ["Whole World"] + list(CONTINENTS) + list(SUBREGIONS) + list(SHORTCUTS)
