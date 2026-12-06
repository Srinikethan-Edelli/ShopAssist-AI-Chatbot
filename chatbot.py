
import json
import re
import urllib.request
import urllib.error
from pathlib import Path

from database import get_order_by_id, get_all_products


# =========================================
# 1. PROJECT CONFIGURATION
# =========================================

BASE_DIR = Path(__file__).resolve().parent
FAQ_PATH = BASE_DIR / "knowledge_base" / "faq.json"

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "llama3.2:3b"

MAX_CHAT_HISTORY = 10
OLLAMA_TIMEOUT = 120


# =========================================
# 2. LOAD FAQ DATABASE
# =========================================

try:
    with open(FAQ_PATH, "r", encoding="utf-8") as file:
        knowledge_base = json.load(file)
except (FileNotFoundError, json.JSONDecodeError) as error:
    print("FAQ database could not be loaded:", error)
    knowledge_base = {}


def get_policy(policy_name, default=None):
    """Safely retrieve a policy from the FAQ database."""
    return knowledge_base.get(policy_name, default or {})


# =========================================
# 3. PRODUCT CATALOGUE
# =========================================

def get_catalogue():
    """
    Retrieve the latest product information from SQLite.
    Product information is never invented by the chatbot.
    """
    try:
        products = get_all_products()
    except Exception as error:
        print("Product catalogue error:", error)
        return []

    catalogue = []

    for product in products:
        try:
            catalogue.append({
                "product_id": str(product["product_id"]),
                "name": str(product["name"]),
                "category": str(product["category"]),
                "description": str(product["description"]),
                "price": float(product["price"]),
                "stock": int(product["stock"]),
                "tags": str(product["tags"]) if product["tags"] else ""
            })
        except (KeyError, IndexError, TypeError, ValueError) as error:
            print("Invalid product record:", error)

    return catalogue


def get_catalogue_context(products=None):
    """Convert verified products into AI-readable JSON."""
    if products is None:
        products = get_catalogue()

    if not products:
        return "The product catalogue is currently unavailable."

    return json.dumps(
        products,
        indent=2,
        ensure_ascii=False
    )


# =========================================
# 4. PRODUCT QUESTION DETECTION
# =========================================

PRODUCT_KEYWORDS = [
    "product", "products",
    "recommend", "recommendation",
    "suggest", "suggestion",
    "looking for", "i need", "i want",
    "buy", "purchase",
    "headphone", "watch", "speaker",
    "cable", "t-shirt", "shirt",
    "shoes", "backpack", "bottle",
    "mug", "lamp", "tea", "chocolate",
    "under", "below", "budget",
    "compare", "comparison",
    "cheapest", "affordable",
    "in stock", "available",
    "price", "cost"
]


def is_product_question(customer_message):
    message = customer_message.lower()
    return any(keyword in message for keyword in PRODUCT_KEYWORDS)


# =========================================
# 5. BUDGET DETECTION
# =========================================

def extract_budget(message):
    """
    Extract a simple GBP budget from customer messages.

    Examples:
    - Under £50
    - Below 30 pounds
    - Budget is 25
    - Less than £100
    """
    message = message.lower().replace(",", "")

    patterns = [
        r"(?:under|below|less than|maximum|max|up to)\s*£?\s*(\d+(?:\.\d{1,2})?)",
        r"budget\s*(?:is|of|around|:)?\s*£?\s*(\d+(?:\.\d{1,2})?)",
        r"£\s*(\d+(?:\.\d{1,2})?)"
    ]

    for pattern in patterns:
        match = re.search(pattern, message)

        if match:
            try:
                return float(match.group(1))
            except ValueError:
                pass

    return None


def filter_products_by_budget(products, budget):
    if budget is None:
        return products

    return [
        product for product in products
        if product["price"] <= budget
    ]


# =========================================
# 6. PRODUCT AVAILABILITY
# =========================================

def get_stock_label(stock):
    if stock <= 0:
        return "Out of stock"

    if stock <= 5:
        return f"Low stock ({stock} available)"

    return f"In stock ({stock} available)"


# =========================================
# 7. PRODUCT COMPARISON
# =========================================

def compare_products(products):
    """Return a comparison based only on verified catalogue fields."""
    if not products:
        return "I couldn't find matching products in our catalogue."

    lines = ["Here is a comparison of the matching products:\n"]

    for product in products:
        lines.append(
            f"**{product['name']}**\n"
            f"- Product ID: {product['product_id']}\n"
            f"- Category: {product['category']}\n"
            f"- Price: £{product['price']:.2f}\n"
            f"- Availability: {get_stock_label(product['stock'])}\n"
            f"- Description: {product['description']}"
        )

    return "\n\n".join(lines)


# =========================================
# 8. OLLAMA AI FUNCTION
# =========================================

def generate_ai_response(
    customer_message,
    chat_history=None,
    catalogue_override=None
):
    chat_history = chat_history or []

    if catalogue_override is None:
        catalogue = get_catalogue()
    else:
        catalogue = catalogue_override

    catalogue_context = get_catalogue_context(catalogue)

    faq_context = json.dumps(
        knowledge_base,
        indent=2,
        ensure_ascii=False
    )

    system_prompt = f"""
You are ShopAssist AI, a professional online shopping
customer support assistant.

YOUR RESPONSIBILITIES:

1. Answer customer questions politely.
2. Recommend products from the verified catalogue.
3. Help customers compare products.
4. Understand customer budgets.
5. Explain order tracking.
6. Explain delivery, returns, refunds and cancellations.
7. Understand follow-up questions.
8. Give clear and concise answers.

IMPORTANT PRODUCT RULES:

- Recommend only products in the supplied catalogue.
- Use exact product names and product IDs.
- Use exact prices in GBP (£).
- Never invent product specifications.
- Never invent ratings, discounts or reviews.
- Never invent stock quantities.
- Never recommend products outside a stated budget.
- If no product matches, explain that clearly.
- Mention when an item is out of stock.
- Do not claim that a product has been purchased or added to a cart.

IMPORTANT ORDER RULES:

- Never invent order details.
- Never invent delivery dates or tracking numbers.
- Never claim an order has been cancelled unless the database confirms it.
- Never claim that a refund has been completed.
- Do not request passwords or payment card information.
- Order information must be verified using the database.

IMPORTANT POLICY RULES:

- Use the supplied FAQ information.
- Do not invent company policies.
- If the FAQ does not contain an answer, explain that confirmed information is unavailable.
- Do not promise a refund or cancellation.

VERIFIED FAQ INFORMATION:

{faq_context}

VERIFIED PRODUCT CATALOGUE:

{catalogue_context}

RESPONSE STYLE:

- Be professional and friendly.
- Use short paragraphs and bullet points.
- For recommendations, include product name, price,
  category, stock availability and reason for recommendation.
- Keep answers easy to understand.
"""

    messages = [
        {
            "role": "system",
            "content": system_prompt
        }
    ]

    # Include recent conversation context.
    for item in chat_history[-MAX_CHAT_HISTORY:]:
        if item.get("role") not in ["user", "assistant"]:
            continue

        content = item.get("content", "")

        if not isinstance(content, str):
            continue

        messages.append({
            "role": item["role"],
            "content": content
        })

    messages.append({
        "role": "user",
        "content": customer_message
    })

    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.2,
            "num_predict": 450
        }
    }

    request = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=OLLAMA_TIMEOUT
        ) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

        answer = result.get(
            "message", {}
        ).get("content", "").strip()

        return answer if answer else None

    except urllib.error.URLError as error:
        print("Ollama connection error:", error)
        return None

    except Exception as error:
        print("AI response error:", error)
        return None


# =========================================
# 9. ORDER IDENTIFICATION
# =========================================

def find_order_id(customer_message, chat_history):
    """Find the latest order ID in the current conversation."""

    match = re.search(
        r"\bORD\d{4}\b",
        customer_message.upper()
    )

    if match:
        return match.group().upper()

    for item in reversed(chat_history):
        if item.get("role") != "user":
            continue

        content = item.get("content", "")

        match = re.search(
            r"\bORD\d{4}\b",
            content.upper()
        )

        if match:
            return match.group().upper()

    return None


def find_email(customer_message, chat_history):
    """Find an email address in the current message or conversation."""

    email_pattern = (
        r"\b[A-Za-z0-9._%+-]+@"
        r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
    )

    match = re.search(email_pattern, customer_message)

    if match:
        return match.group().lower()

    for item in reversed(chat_history):
        if item.get("role") != "user":
            continue

        content = item.get("content", "")
        match = re.search(email_pattern, content)

        if match:
            return match.group().lower()

    return None


# =========================================
# 10. ORDER TRACKING
# =========================================

def track_order(customer_message, chat_history):
    order_id = find_order_id(
        customer_message,
        chat_history
    )

    if not order_id:
        return None

    try:
        order = get_order_by_id(order_id)
    except Exception as error:
        print("Order lookup error:", error)
        return (
            "I'm unable to access order information right now. "
            "Please try again later."
        )

    if order is None:
        return "Sorry, I couldn't find that order in our records."

    email = find_email(
        customer_message,
        chat_history
    )

    if not email:
        return (
            f"I found order {order_id}.\n\n"
            "For security, please provide the email address "
            "registered with this order."
        )

    if email.lower() != order["customer_email"].lower():
        return (
            "Sorry, the email address does not match "
            "our order records. Please check it and try again."
        )

    return (
        "Email verification successful!\n\n"
        f"**Order ID:** {order['order_id']}\n\n"
        f"**Product:** {order['product']}\n\n"
        f"**Order status:** {order['status']}\n\n"
        f"**Estimated delivery:** {order['estimated_delivery']}"
    )


# =========================================
# 11. POLICY RESPONSES
# =========================================

def get_delivery_response():
    delivery = get_policy("delivery_policy")

    if not delivery:
        return (
            "I don't currently have confirmed delivery policy "
            "information. Please contact customer support."
        )

    standard = delivery.get("standard_delivery")
    express = delivery.get("express_delivery")

    response = []

    if standard:
        response.append(
            f"Standard delivery: {standard}"
        )

    if express:
        response.append(
            f"Express delivery: {express}"
        )

    return "\n\n".join(response) if response else (
        "I don't have confirmed delivery information."
    )


def get_return_response():
    returns = get_policy("return_policy")

    if not returns:
        return "I don't have confirmed return policy information."

    period = returns.get("return_period")

    response = []

    if period:
        response.append(
            f"Our return period is {period}."
        )

    response.append(
        "Would you like to know the return conditions "
        "or the return process?"
    )

    return "\n\n".join(response)


def get_return_conditions():
    returns = get_policy("return_policy")
    conditions = returns.get("conditions", [])

    if not conditions:
        return "I don't have confirmed return conditions available."

    condition_text = "\n".join(
        f"- {condition}"
        for condition in conditions
    )

    return f"Here are our return conditions:\n\n{condition_text}"


def get_return_process():
    returns = get_policy("return_policy")
    steps = returns.get("return_process", [])

    if not steps:
        return "I don't have confirmed return process information."

    process_text = "\n".join(
        f"{index}. {step}"
        for index, step in enumerate(steps, start=1)
    )

    return f"Here is the return process:\n\n{process_text}"


def get_refund_response():
    refunds = get_policy("refund_policy")

    if not refunds:
        return "I don't have confirmed refund policy information."

    response = []

    if refunds.get("processing_time"):
        response.append(
            f"Refund processing time: {refunds['processing_time']}."
        )

    if refunds.get("refund_method"):
        response.append(
            f"Refund method: {refunds['refund_method']}."
        )

    if refunds.get("conditions"):
        response.append(
            str(refunds["conditions"])
        )

    return "\n\n".join(response) if response else (
        "I don't have confirmed refund information."
    )


def get_cancellation_response():
    cancellation = get_policy("cancellation_policy")

    if not cancellation:
        return (
            "Cancellation depends on the order status. "
            "Please check My Orders in your ShopAssist account."
        )

    response = []

    if cancellation.get("cancellation"):
        response.append(
            str(cancellation["cancellation"])
        )

    if cancellation.get("after_dispatch"):
        response.append(
            str(cancellation["after_dispatch"])
        )

    response.append(
        "You can check your order in My Orders. "
        "The chatbot cannot cancel an order directly."
    )

    return "\n\n".join(response)


# =========================================
# 12. MAIN CHATBOT FUNCTION
# =========================================

def get_response(customer_message, chat_history=None):

    message = customer_message.lower().strip()
    chat_history = chat_history or []

    if not message:
        return "Please enter a message so I can help you."

    previous_user_messages = [
        item.get("content", "").lower()
        for item in chat_history
        if item.get("role") == "user"
    ]

    previous_context = " ".join(previous_user_messages)

    # =====================================
    # 12.1 GREETING
    # =====================================

    if message in [
        "hi",
        "hello",
        "hey",
        "good morning",
        "good afternoon",
        "good evening"
    ]:
        return (
            "Hello! Welcome to ShopAssist AI.\n\n"
            "I can help you with:\n"
            "- Product recommendations\n"
            "- Product comparisons\n"
            "- Order tracking\n"
            "- Delivery information\n"
            "- Returns and refunds\n"
            "- Cancellation guidance\n\n"
            "How can I help you today?"
        )

    # =====================================
    # 12.2 THANK YOU
    # =====================================

    if message in [
        "thanks",
        "thank you",
        "thanks a lot",
        "thank you so much"
    ]:
        return (
            "You're very welcome! "
            "Is there anything else I can help you with?"
        )

    # =====================================
    # 12.3 ORDER TRACKING
    # =====================================

    order_id = find_order_id(
        customer_message,
        chat_history
    )

    tracking_keywords = [
        "track",
        "tracking",
        "order status",
        "where is my order",
        "check my order",
        "my order",
        "order details"
    ]

    if order_id or any(
        keyword in message
        for keyword in tracking_keywords
    ):
        if order_id:
            return track_order(
                customer_message,
                chat_history
            )

        return (
            "I'd be happy to help you track your order.\n\n"
            "Please provide your order ID, for example ORD1001."
        )

    # =====================================
    # 12.4 RETURN CONDITIONS
    # =====================================

    if any(word in message for word in [
        "conditions",
        "requirements"
    ]):
        if "return" in previous_context:
            return get_return_conditions()

    # =====================================
    # 12.5 RETURN PROCESS
    # =====================================

    if any(word in message for word in [
        "process",
        "steps",
        "how do i return",
        "how to return"
    ]):
        if "return" in previous_context:
            return get_return_process()

    # =====================================
    # 12.6 DELIVERY QUESTIONS
    # =====================================

    if any(word in message for word in [
        "delivery",
        "shipping",
        "deliver",
        "delivery time",
        "how long will my order take",
        "when will my order arrive"
    ]):
        return get_delivery_response()

    # =====================================
    # 12.7 RETURN QUESTIONS
    # =====================================

    if any(word in message for word in [
        "return",
        "send back",
        "exchange"
    ]):
        return get_return_response()

    # =====================================
    # 12.8 REFUND QUESTIONS
    # =====================================

    if any(word in message for word in [
        "refund",
        "money back",
        "reimbursement",
        "get my money",
        "payment returned"
    ]):
        return get_refund_response()

    # =====================================
    # 12.9 CANCELLATION QUESTIONS
    # =====================================

    if any(word in message for word in [
        "cancel",
        "cancellation",
        "stop my order",
        "cancel my purchase"
    ]):
        return get_cancellation_response()

    # =====================================
    # 12.10 PRODUCT RECOMMENDATIONS
    # =====================================

    if is_product_question(customer_message):

        products = get_catalogue()

        if not products:
            return (
                "Sorry, the ShopAssist product catalogue "
                "is currently unavailable. Please try again later."
            )

        budget = extract_budget(customer_message)

        matching_products = filter_products_by_budget(
            products,
            budget
        )

        if budget is not None and not matching_products:
            return (
                f"Sorry, we don't currently have products "
                f"listed within your budget of £{budget:.2f}.\n\n"
                "Would you like to consider a higher budget?"
            )

        if "compare" in message or "comparison" in message:
            return compare_products(matching_products)

        # Do not recommend products with zero stock.
        available_products = [
            product for product in matching_products
            if product["stock"] > 0
        ]

        if not available_products:
            return (
                "The matching products are currently out of stock. "
                "Please check again later."
            )

        ai_answer = generate_ai_response(
            customer_message,
            chat_history,
            available_products
        )

        if ai_answer:
            return ai_answer

        return (
            "I'm unable to access the product recommendation "
            "service right now. Please check that Ollama is running."
        )

    # =====================================
    # 12.11 GENERAL AI RESPONSE
    # =====================================

    ai_answer = generate_ai_response(
        customer_message,
        chat_history
    )

    if ai_answer:
        return ai_answer

    # =====================================
    # 12.12 FINAL FALLBACK
    # =====================================

    return (
        "I'm sorry, I couldn't process your question right now.\n\n"
        "Please try again or contact ShopAssist customer support."
    )
