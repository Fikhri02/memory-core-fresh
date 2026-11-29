# Orders API — design

## Requirements

1. Only signed-in staff can view an order or cancel one.
2. Cancelling an order must write an audit log entry recording who cancelled it, when, and which order.
3. Order lookups use parameterised SQL only.
