"""The choices students see as buttons. Change them here to fit another college."""

BRANCHES = ["Computer", "IT", "E&TC", "AI & DS", "Mechanical", "Civil", "Electrical"]
ROLES = ["Software", "Data", "Electronics", "Testing", "Sales and Marketing", "Other"]
LOCATIONS = ["Pune", "Mumbai", "Bengaluru", "Hyderabad", "Delhi NCR", "Chennai", "Remote", "Other"]
MIN_PAY = [0, 15000, 25000, 40000, 60000]  # rupees per month

# Other names for the same place, so "Gurgaon" in a notice matches a student who chose "Delhi NCR"
CITY_NAMES = {
    "pune": "Pune", "hinjewadi": "Pune", "hinjawadi": "Pune",
    "mumbai": "Mumbai", "navi mumbai": "Mumbai", "thane": "Mumbai",
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru",
    "hyderabad": "Hyderabad", "chennai": "Chennai",
    "delhi": "Delhi NCR", "new delhi": "Delhi NCR", "gurgaon": "Delhi NCR",
    "gurugram": "Delhi NCR", "noida": "Delhi NCR", "delhi ncr": "Delhi NCR",
    "remote": "Remote", "work from home": "Remote", "wfh": "Remote",
}
