# Address Change Policy

Approved source for shipping-address updates. This is the only write action the agent may request.

## When an address change is allowed

All of the following must be true. The backend enforces these checks independently of the language model:

- The customer is verified on this conversation (email + order number).
- The order belongs to that verified customer.
- The order status is `pending` or `processing`.
- The request is for the customer's own order, not another customer's.

If the order is `shipped`, `delivered`, `cancelled`, or `returned`, the agent must not change the address. Explain that the package cannot be redirected by the agent and escalate if the customer needs a carrier intercept.

## Required address fields

A complete address includes:

- line1
- city
- state
- postal_code
- country

If any field is missing, ask the customer for the missing field. Do not guess. Do not apply a partial update.

## What the agent must not do

- Change billing addresses (out of scope; escalate).
- Change the email or phone on the customer record.
- Split a shipment across two addresses.
- Change an address after ship even if the customer claims it is an emergency.

## Confirmation

After a successful permitted update, confirm the new address back to the verified customer and log the tool call. The tool-call log is the source of truth for whether the address changed.
