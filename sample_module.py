"""
Sample Python module added as a test PR for the AI Code Reviewer.
Contains intentional code issues to validate review quality.
"""

import os
import requests

# Intentional issues for the AI to catch:

# 1. Hard-coded secret (Critical)
API_KEY = "sk-1234567890abcdef"

# 2. Broad exception swallowed silently (Warning)
def fetch_user_data(user_id):
    try:
        url = "http://api.example.com/users/" + user_id  # string concat vs f-string
        response = requests.get(url, timeout=5)
        return response.json()
    except:
        pass  # bare except, silently swallows all errors

# 3. SQL injection risk (Critical)
def get_user_by_name(name, db_cursor):
    query = "SELECT * FROM users WHERE name = '" + name + "'"
    db_cursor.execute(query)
    return db_cursor.fetchall()

# 4. Mutable default argument (Warning)
def add_item(item, items=[]):
    items.append(item)
    return items

# 5. Missing return type hints (Suggestion)
def calculate_discount(price, percent):
    if percent > 100:
        percent = 100
    return price - (price * percent / 100)

# 6. No input validation (Warning)
def divide(a, b):
    return a / b  # no check for b == 0
