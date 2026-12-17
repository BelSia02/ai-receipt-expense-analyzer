
import re
from datetime import datetime

def categorize_item(item_name):
    name = item_name.lower()

    categories = {
        "Food": [
            # General food and drinks
            "food", "rice", "noodle", "noodles", "bread",
            "coffee", "tea", "milk", "chicken", "beef",
            "fish", "egg", "eggs", "burger", "pizza",
            "restaurant", "meal", "drink", "coke",

            # Items from your receipt samples
            "entree", "entrée", "platter", "striploin",
            "eyefillet", "ribeye", "cheddar mash",
            "red wine", "chocolate shake", "plain chicken",
            "french fries", "onion rings", "crab", "greens",
            "arroz", "taco", "pescado", "pollo",
            "carne asada", "chorizo", "horchata", "carnitas",
            "waffle", "french toast", "home fries",
            "banana", "whipped cream", "lunch"
        ],
        "Transport": [
            "petrol", "fuel", "parking", "toll", "grab",
            "taxi", "bus", "train"
        ],
        "Shopping": [
            "shirt", "clothes", "shoes", "bag", "dress",
            "soap", "detergent", "tissue", "bottle"
        ],
        "Pets": [
            "pet", "cat", "dog", "kibble", "cat food",
            "dog food", "litter", "treat"
        ],
        "Healthcare": [
            "medicine", "vitamin", "mask", "bandage",
            "pharmacy"
        ],
        "Personal Care": [
            "shampoo", "toothpaste", "toothbrush",
            "skincare", "lotion"
        ]
    }

    for category, keywords in categories.items():
        if any(keyword in name for keyword in keywords):
            return category

    return "Other"


def parse_receipt_text(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    # Merchant name: collect the first uppercase lines
    merchant_parts = []

    for line in lines:
        if line.lower().startswith("level") or re.search(r"\d{2,}", line):
            break

        if line.isupper() or "’" in line or "'" in line:
            merchant_parts.append(line)

        if len(merchant_parts) == 2:
            break

    merchant = " ".join(merchant_parts).title()

    # Receipt date
    date = None
    date_match = re.search(
        r"Date:\s*(\d{1,2}/\d{1,2}/\d{2,4})",
        text,
        re.IGNORECASE
    )

    if date_match:
        date_text = date_match.group(1)

        for date_format in ("%d/%m/%y", "%d/%m/%Y"):
            try:
                date = datetime.strptime(
                    date_text, date_format
                ).strftime("%Y-%m-%d")
                break
            except ValueError:
                pass

    # Receipt time
    time = None
    time_match = re.search(
        r"Time:\s*(\d{1,2}:\d{2}\s*[AP]M)",
        text,
        re.IGNORECASE
    )

    if time_match:
        time = time_match.group(1).upper()

    # Receipt total (not subtotal)
    total = None
    total_match = re.search(
        r"\bTOTAL\b\s*[:| ]*\$?\s*(\d+\.\d{1,2})",
        text,
        re.IGNORECASE
    )

    if total_match:
        total = float(total_match.group(1))

    # Item lines: quantity, item name, line total
    items = []

    for line in lines:
        if re.search(r"subtotal|^\s*total\b", line, re.IGNORECASE):
            continue

        item_match = re.match(
            r"^\s*(\d+)\s+(.+?)\s+\$?(\d+\.\d{1,2})\s*$",
            line
        )

        if item_match:
            quantity = int(item_match.group(1))
            item_name = item_match.group(2).strip()
            line_total = float(item_match.group(3))

            items.append({
                "item_name": item_name.title(),
                "quantity": quantity,
                "item_total": line_total,
                "category": categorize_item(item_name)
            })

    return {
        "merchant": merchant,
        "receipt_date": date,
        "receipt_time": time,
        "total": total,
        "items": items
    }
