
import sqlite3
import json
import hashlib
import secrets
import hmac
import re
import math
from pathlib import Path


# =========================================
# 1. PROJECT CONFIGURATION
# =========================================

BASE_DIR = Path(__file__).resolve().parent

DB_PATH = BASE_DIR / "shopassist.db"
ORDERS_PATH = BASE_DIR / "knowledge_base" / "orders.json"
PRODUCTS_PATH = BASE_DIR / "knowledge_base" / "products.json"

PASSWORD_ITERATIONS = 600000
PASSWORD_SALT_BYTES = 16

MAX_NAME_LENGTH = 100
MAX_EMAIL_LENGTH = 254
MAX_PASSWORD_LENGTH = 128
MAX_DESCRIPTION_LENGTH = 2000
MAX_CATEGORY_LENGTH = 80
MAX_PRODUCT_NAME_LENGTH = 150
MAX_PRODUCT_TAGS_LENGTH = 1000
MAX_CART_ITEMS = 50
MAX_ORDER_QUANTITY = 100


# =========================================
# 2. VALIDATION HELPERS
# =========================================

def validate_name(name):
    if not isinstance(name, str):
        return False

    name = name.strip()

    return (
        1 <= len(name) <= MAX_NAME_LENGTH
        and not any(ord(char) < 32 for char in name)
    )


def validate_email(email):
    if not isinstance(email, str):
        return False

    email = email.strip().lower()

    if len(email) > MAX_EMAIL_LENGTH:
        return False

    pattern = r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"

    return bool(re.fullmatch(pattern, email))


def validate_password(password):
    return (
        isinstance(password, str)
        and 8 <= len(password) <= MAX_PASSWORD_LENGTH
        and not password.isspace()
    )


def validate_product_id(product_id):
    if not isinstance(product_id, str):
        return False

    product_id = product_id.strip()

    return (
        1 <= len(product_id) <= 50
        and bool(re.fullmatch(r"[A-Za-z0-9_-]+", product_id))
    )


def validate_price(price):
    try:
        value = float(price)
    except (TypeError, ValueError):
        return False

    return math.isfinite(value) and 0 <= value <= 1000000


def validate_stock(stock):
    try:
        value = int(stock)
    except (TypeError, ValueError):
        return False

    return (
        not isinstance(stock, bool)
        and value == float(stock)
        and 0 <= value <= 1000000
    )


def normalise_tags(tags):
    """
    Store tags as a JSON array.

    Accepts:
    - A Python list
    - A JSON list string
    - Comma-separated text
    """

    if tags is None:
        return []

    if isinstance(tags, list):
        values = tags

    elif isinstance(tags, str):
        text = tags.strip()

        if not text:
            return []

        try:
            decoded = json.loads(text)

            if isinstance(decoded, list):
                values = decoded
            else:
                values = text.split(",")

        except json.JSONDecodeError:
            values = text.split(",")

    else:
        raise ValueError("Product tags must be text or a list.")

    cleaned = []

    for item in values:
        if not isinstance(item, str):
            continue

        item = item.strip()

        if item and len(item) <= 50:
            cleaned.append(item)

    return cleaned[:30]


def decode_tags(tags):
    """Safely decode stored product tags."""

    if not tags:
        return []

    try:
        decoded = json.loads(tags)

        if isinstance(decoded, list):
            return [
                str(item).strip()
                for item in decoded
                if str(item).strip()
            ]

    except (json.JSONDecodeError, TypeError):
        pass

    # Support older records containing plain text tags.
    if isinstance(tags, str):
        return [
            item.strip()
            for item in tags.split(",")
            if item.strip()
        ]

    return []


# =========================================
# 3. DATABASE CONNECTION
# =========================================

def get_connection():
    connection = sqlite3.connect(
        DB_PATH,
        timeout=30,
        isolation_level="DEFERRED"
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")

    return connection


# =========================================
# 4. CREATE DATABASE TABLES
# =========================================

def create_database():
    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS customers (
                customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                customer_name TEXT NOT NULL,
                customer_email TEXT NOT NULL,
                product TEXT NOT NULL,
                status TEXT NOT NULL,
                estimated_delivery TEXT NOT NULL
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS products (
                product_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                price REAL NOT NULL CHECK(price >= 0),
                stock INTEGER NOT NULL CHECK(stock >= 0),
                tags TEXT
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS order_items (
                order_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id TEXT NOT NULL,
                product_id TEXT NOT NULL,
                product_name TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                unit_price REAL NOT NULL CHECK(unit_price >= 0),

                FOREIGN KEY (order_id)
                    REFERENCES orders(order_id),

                FOREIGN KEY (product_id)
                    REFERENCES products(product_id)
            )
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_orders_customer_email
            ON orders(customer_email)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_order_items_order_id
            ON order_items(order_id)
        """)

        connection.commit()

    except sqlite3.Error:
        connection.rollback()
        raise

    finally:
        connection.close()

    import_sample_orders()
    import_products()

    print("ShopAssist database initialised successfully!")


# =========================================
# 5. IMPORT SAMPLE ORDERS
# =========================================

def import_sample_orders():
    if not ORDERS_PATH.exists():
        print("Orders JSON file not found.")
        return

    try:
        with open(ORDERS_PATH, "r", encoding="utf-8") as file:
            orders = json.load(file)

        if not isinstance(orders, dict):
            raise ValueError("Invalid orders JSON format.")

    except (OSError, json.JSONDecodeError, ValueError) as error:
        print("Unable to read sample orders:", error)
        return

    connection = get_connection()

    try:
        cursor = connection.cursor()

        for order_id, details in orders.items():
            if not isinstance(details, dict):
                continue

            required_fields = [
                "customer_name",
                "customer_email",
                "product",
                "status",
                "estimated_delivery"
            ]

            if not all(field in details for field in required_fields):
                continue

            cursor.execute("""
                INSERT OR IGNORE INTO orders (
                    order_id,
                    customer_name,
                    customer_email,
                    product,
                    status,
                    estimated_delivery
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                str(order_id),
                str(details["customer_name"]),
                str(details["customer_email"]).strip().lower(),
                str(details["product"]),
                str(details["status"]),
                str(details["estimated_delivery"])
            ))

        connection.commit()

    except sqlite3.Error as error:
        connection.rollback()
        print("Sample order import error:", error)

    finally:
        connection.close()


# =========================================
# 6. IMPORT PRODUCT CATALOGUE
# =========================================

def import_products():
    if not PRODUCTS_PATH.exists():
        print("Products JSON file not found.")
        return

    try:
        with open(PRODUCTS_PATH, "r", encoding="utf-8") as file:
            data = json.load(file)

        products = data.get("products", [])

        if not isinstance(products, list):
            raise ValueError("Invalid product catalogue format.")

    except (OSError, json.JSONDecodeError, ValueError) as error:
        print("Unable to read product catalogue:", error)
        return

    connection = get_connection()

    try:
        cursor = connection.cursor()

        for product in products:
            if not isinstance(product, dict):
                continue

            product_id = str(product.get("product_id", "")).strip()
            name = str(product.get("name", "")).strip()
            category = str(product.get("category", "")).strip()
            description = str(product.get("description", "")).strip()

            price = product.get("price")
            stock = product.get("stock")

            if (
                not validate_product_id(product_id)
                or not name
                or len(name) > MAX_PRODUCT_NAME_LENGTH
                or not category
                or len(category) > MAX_CATEGORY_LENGTH
                or not validate_price(price)
                or not validate_stock(stock)
            ):
                continue

            tags = normalise_tags(product.get("tags", []))

            cursor.execute("""
                INSERT OR IGNORE INTO products (
                    product_id,
                    name,
                    category,
                    description,
                    price,
                    stock,
                    tags
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                product_id,
                name,
                category,
                description[:MAX_DESCRIPTION_LENGTH],
                float(price),
                int(stock),
                json.dumps(tags)
            ))

        connection.commit()

    except (sqlite3.Error, ValueError) as error:
        connection.rollback()
        print("Product import error:", error)

    finally:
        connection.close()


# =========================================
# 7. ORDER TRACKING
# =========================================

def get_order_by_id(order_id):
    if not isinstance(order_id, str):
        return None

    order_id = order_id.strip()

    if not order_id:
        return None

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            "SELECT * FROM orders WHERE order_id = ?",
            (order_id,)
        )

        result = cursor.fetchone()

        return dict(result) if result else None

    finally:
        connection.close()


def get_customer_orders(customer_email):
    if not validate_email(customer_email):
        return []

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT *
            FROM orders
            WHERE lower(customer_email) = lower(?)
            ORDER BY rowid DESC
        """, (customer_email.strip(),))

        return [dict(row) for row in cursor.fetchall()]

    finally:
        connection.close()


def get_order_items(order_id):
    if not isinstance(order_id, str) or not order_id.strip():
        return []

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                product_id,
                product_name,
                quantity,
                unit_price,
                quantity * unit_price AS line_total
            FROM order_items
            WHERE order_id = ?
            ORDER BY order_item_id
        """, (order_id.strip(),))

        return [dict(row) for row in cursor.fetchall()]

    finally:
        connection.close()


# =========================================
# 8. CUSTOMER REGISTRATION
# =========================================

def register_customer(customer_name, email, password):
    if not isinstance(customer_name, str):
        return False, "Please enter a valid name."

    if not isinstance(email, str):
        return False, "Please enter a valid email address."

    customer_name = customer_name.strip()
    email = email.strip().lower()

    if not validate_name(customer_name):
        return False, "Please enter a valid name."

    if not validate_email(email):
        return False, "Please enter a valid email address."

    if not validate_password(password):
        return False, (
            "Password must contain 8 to 128 characters "
            "and cannot be blank."
        )

    salt = secrets.token_bytes(PASSWORD_SALT_BYTES)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS
    )

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO customers (
                customer_name,
                email,
                password_hash,
                password_salt
            )
            VALUES (?, ?, ?, ?)
        """, (
            customer_name,
            email,
            password_hash.hex(),
            salt.hex()
        ))

        connection.commit()

        return True, "Account created successfully!"

    except sqlite3.IntegrityError:
        return False, "This email is already registered."

    except sqlite3.Error:
        connection.rollback()
        return False, "Unable to create your account. Please try again."

    finally:
        connection.close()


# =========================================
# 9. CUSTOMER LOGIN
# =========================================

def authenticate_customer(email, password):
    if not isinstance(email, str) or not isinstance(password, str):
        return None

    email = email.strip().lower()

    if not validate_email(email):
        return None

    if not password or len(password) > MAX_PASSWORD_LENGTH:
        return None

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT
                customer_id,
                customer_name,
                email,
                password_hash,
                password_salt
            FROM customers
            WHERE email = ?
        """, (email,))

        customer = cursor.fetchone()

    finally:
        connection.close()

    if not customer:
        return None

    try:
        customer = dict(customer)

        salt = bytes.fromhex(customer["password_salt"])

        stored_hash = bytes.fromhex(customer["password_hash"])

        entered_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            PASSWORD_ITERATIONS
        )

        if hmac.compare_digest(entered_hash, stored_hash):
            return {
                "customer_id": customer["customer_id"],
                "customer_name": customer["customer_name"],
                "email": customer["email"]
            }

    except (ValueError, TypeError, KeyError):
        return None

    return None


# =========================================
# 10. UPDATE CUSTOMER PROFILE
# =========================================

def update_customer_name(customer_id, customer_name):
    if not isinstance(customer_name, str):
        return False, "Please enter a valid name."

    customer_name = customer_name.strip()

    if not validate_name(customer_name):
        return False, "Please enter a valid name."

    try:
        customer_id = int(customer_id)

        if customer_id <= 0:
            return False, "Invalid customer account."

    except (TypeError, ValueError):
        return False, "Invalid customer account."

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            UPDATE customers
            SET customer_name = ?
            WHERE customer_id = ?
        """, (customer_name, customer_id))

        connection.commit()

        if cursor.rowcount == 1:
            return True, "Your profile has been updated successfully!"

        return False, "Unable to update your profile."

    except sqlite3.Error:
        connection.rollback()
        return False, "Unable to update your profile. Please try again."

    finally:
        connection.close()


# =========================================
# 11. GET ALL PRODUCTS
# =========================================

def get_all_products():
    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("SELECT * FROM products ORDER BY name")

        products = [dict(row) for row in cursor.fetchall()]

    finally:
        connection.close()

    for product in products:
        product["tags"] = decode_tags(product.get("tags"))

    return products


# =========================================
# 12. GET PRODUCT BY ID
# =========================================

def get_product_by_id(product_id):
    if not validate_product_id(product_id):
        return None

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            "SELECT * FROM products WHERE product_id = ?",
            (product_id.strip(),)
        )

        result = cursor.fetchone()

    finally:
        connection.close()

    if result:
        product = dict(result)
        product["tags"] = decode_tags(product.get("tags"))
        return product

    return None


# =========================================
# 13. SEARCH PRODUCTS
# =========================================

def search_products(search_query=""):
    if not isinstance(search_query, str):
        search_query = ""

    search_query = search_query.strip()[:100]

    connection = get_connection()

    try:
        cursor = connection.cursor()

        if search_query:
            keyword = f"%{search_query}%"

            cursor.execute("""
                SELECT *
                FROM products
                WHERE
                    name LIKE ?
                    OR category LIKE ?
                    OR description LIKE ?
                    OR tags LIKE ?
                ORDER BY name
            """, (keyword, keyword, keyword, keyword))

        else:
            cursor.execute("SELECT * FROM products ORDER BY name")

        products = [dict(row) for row in cursor.fetchall()]

    finally:
        connection.close()

    for product in products:
        product["tags"] = decode_tags(product.get("tags"))

    return products


# =========================================
# 14. FILTER PRODUCTS
# =========================================

def filter_products(category=None, min_price=0, max_price=None):
    if not validate_price(min_price):
        min_price = 0

    if max_price is not None and not validate_price(max_price):
        max_price = None

    if max_price is not None and max_price < min_price:
        return []

    connection = get_connection()

    try:
        cursor = connection.cursor()

        query = "SELECT * FROM products WHERE price >= ?"
        parameters = [float(min_price)]

        if category and category != "All":
            if not isinstance(category, str):
                return []

            query += " AND category = ?"
            parameters.append(category.strip())

        if max_price is not None:
            query += " AND price <= ?"
            parameters.append(float(max_price))

        query += " ORDER BY price ASC"

        cursor.execute(query, parameters)

        products = [dict(row) for row in cursor.fetchall()]

    finally:
        connection.close()

    for product in products:
        product["tags"] = decode_tags(product.get("tags"))

    return products


# =========================================
# 15. GET PRODUCT CATEGORIES
# =========================================

def get_product_categories():
    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT DISTINCT category
            FROM products
            ORDER BY category
        """)

        return [row["category"] for row in cursor.fetchall()]

    finally:
        connection.close()


# =========================================
# 16. PLACE CUSTOMER ORDER
# =========================================

def place_order(customer_name, customer_email, cart_items):
    """
    Create an order from verified database products.

    cart_items format:
    [
        {"product_id": "PRD1001", "quantity": 2}
    ]

    Returns:
        (True, success_message, order_id)
        (False, error_message, None)
    """

    if not isinstance(customer_name, str):
        return False, "Customer details are invalid.", None

    if not isinstance(customer_email, str):
        return False, "Customer details are invalid.", None

    customer_name = customer_name.strip()
    customer_email = customer_email.strip().lower()

    if not validate_name(customer_name):
        return False, "Customer name is invalid.", None

    if not validate_email(customer_email):
        return False, "Customer email is invalid.", None

    if not isinstance(cart_items, list) or not cart_items:
        return False, "Your shopping cart is empty.", None

    if len(cart_items) > MAX_CART_ITEMS:
        return False, "Your cart contains too many different products.", None

    quantities = {}

    try:
        for item in cart_items:
            if not isinstance(item, dict):
                return False, "The shopping cart contains an invalid item.", None

            product_id = str(item.get("product_id", "")).strip()
            raw_quantity = item.get("quantity")

            if not validate_product_id(product_id):
                return False, "A cart item has an invalid product ID.", None

            if isinstance(raw_quantity, bool):
                return False, "A product quantity is invalid.", None

            quantity = int(raw_quantity)

            if quantity < 1 or quantity > MAX_ORDER_QUANTITY:
                return False, "Product quantities must be between 1 and 100.", None

            if quantity != float(raw_quantity):
                return False, "A product quantity is invalid.", None

            quantities[product_id] = (
                quantities.get(product_id, 0) + quantity
            )

            if quantities[product_id] > MAX_ORDER_QUANTITY:
                return False, "The requested product quantity is too high.", None

    except (TypeError, ValueError, OverflowError):
        return False, "The shopping cart contains an invalid item.", None

    connection = get_connection()

    try:
        connection.execute("BEGIN IMMEDIATE")

        cursor = connection.cursor()

        # Verify that the customer exists and use the registered name.
        cursor.execute("""
            SELECT customer_id, customer_name, email
            FROM customers
            WHERE lower(email) = lower(?)
        """, (customer_email,))

        customer = cursor.fetchone()

        if customer is None:
            connection.rollback()
            return False, "Please sign in with a registered customer account.", None

        if customer["customer_name"].strip() != customer_name:
            connection.rollback()
            return False, "Customer account details could not be verified. Please sign in again.", None

        verified_items = []
        total_amount = 0.0

        for product_id, quantity in quantities.items():
            cursor.execute("""
                SELECT product_id, name, price, stock
                FROM products
                WHERE product_id = ?
            """, (product_id,))

            product = cursor.fetchone()

            if product is None:
                connection.rollback()
                return False, f"Product {product_id} no longer exists.", None

            if int(product["stock"]) < quantity:
                connection.rollback()

                return (
                    False,
                    f"Not enough stock for {product['name']}. "
                    f"Available quantity: {product['stock']}.",
                    None
                )

            unit_price = float(product["price"])

            if not validate_price(unit_price):
                connection.rollback()
                return False, "A product has an invalid price.", None

            line_total = round(unit_price * quantity, 2)
            total_amount += line_total

            verified_items.append({
                "product_id": product["product_id"],
                "product_name": product["name"],
                "quantity": quantity,
                "unit_price": unit_price
            })

        order_id = None

        for _ in range(100):
            candidate = f"ORD{secrets.randbelow(9000) + 1000}"

            cursor.execute(
                "SELECT 1 FROM orders WHERE order_id = ?",
                (candidate,)
            )

            if cursor.fetchone() is None:
                order_id = candidate
                break

        if order_id is None:
            connection.rollback()
            return False, "Unable to generate an order ID. Please try again.", None

        product_summary = "; ".join(
            f"{item['product_name']} x {item['quantity']}"
            for item in verified_items
        )

        cursor.execute("""
            INSERT INTO orders (
                order_id,
                customer_name,
                customer_email,
                product,
                status,
                estimated_delivery
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            order_id,
            customer["customer_name"],
            customer["email"],
            product_summary,
            "Placed",
            "To be confirmed"
        ))

        for item in verified_items:
            cursor.execute("""
                INSERT INTO order_items (
                    order_id,
                    product_id,
                    product_name,
                    quantity,
                    unit_price
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                order_id,
                item["product_id"],
                item["product_name"],
                item["quantity"],
                item["unit_price"]
            ))

            cursor.execute("""
                UPDATE products
                SET stock = stock - ?
                WHERE product_id = ?
                  AND stock >= ?
            """, (
                item["quantity"],
                item["product_id"],
                item["quantity"]
            ))

            if cursor.rowcount != 1:
                raise sqlite3.IntegrityError(
                    "Product stock changed during checkout."
                )

        connection.commit()

        return (
            True,
            f"Your order has been placed successfully. Total: £{total_amount:.2f}.",
            order_id
        )

    except sqlite3.Error as error:
        connection.rollback()

        print("Order creation database error:", error)

        return (
            False,
            "A database error occurred while placing your order. Please try again.",
            None
        )

    finally:
        connection.close()


# =========================================
# 17. CANCEL CUSTOMER ORDER
# =========================================

def cancel_order(order_id, customer_email):
    """
    Cancel an order only when:
    - The order exists.
    - It belongs to the supplied customer email.
    - Its current status is Placed.
    - Its order items are available.

    Stock restoration and status update happen
    inside one database transaction.
    """

    if not isinstance(order_id, str):
        return False, "Invalid order details."

    if not isinstance(customer_email, str):
        return False, "Invalid order details."

    order_id = order_id.strip()
    customer_email = customer_email.strip().lower()

    if not order_id or not validate_email(customer_email):
        return False, "Order details are invalid."

    connection = get_connection()

    try:
        connection.execute("BEGIN IMMEDIATE")

        cursor = connection.cursor()

        cursor.execute("""
            SELECT order_id, status
            FROM orders
            WHERE order_id = ?
              AND lower(customer_email) = lower(?)
        """, (order_id, customer_email))

        order = cursor.fetchone()

        if order is None:
            connection.rollback()
            return False, "This order was not found in your account."

        if str(order["status"]).strip().lower() != "placed":
            connection.rollback()
            return False, "This order can no longer be cancelled."

        cursor.execute("""
            SELECT product_id, quantity
            FROM order_items
            WHERE order_id = ?
        """, (order_id,))

        items = cursor.fetchall()

        if not items:
            connection.rollback()

            return (
                False,
                "This order has no saved item details, so its stock cannot be safely restored."
            )

        # Restore stock only for valid, existing products.
        for item in items:
            quantity = int(item["quantity"])

            if quantity <= 0:
                raise sqlite3.IntegrityError("Invalid saved order quantity.")

            cursor.execute("""
                UPDATE products
                SET stock = stock + ?
                WHERE product_id = ?
            """, (
                quantity,
                item["product_id"]
            ))

            if cursor.rowcount != 1:
                raise sqlite3.IntegrityError(
                    "A product linked to this order no longer exists."
                )

        cursor.execute("""
            UPDATE orders
            SET status = 'Cancelled'
            WHERE order_id = ?
              AND lower(customer_email) = lower(?)
              AND lower(status) = 'placed'
        """, (order_id, customer_email))

        if cursor.rowcount != 1:
            connection.rollback()
            return False, "The order status changed. Refresh and try again."

        connection.commit()

        return (
            True,
            f"Order {order_id} has been cancelled. The product stock has been restored."
        )

    except sqlite3.Error as error:
        connection.rollback()

        print("Order cancellation database error:", error)

        return (
            False,
            "A database error occurred while cancelling your order."
        )

    finally:
        connection.close()


# =========================================
# 18. INITIALISE DATABASE WHEN RUN DIRECTLY
# =========================================

if __name__ == "__main__":
    create_database()
