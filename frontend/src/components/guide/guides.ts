/** Walkthroughs BIZIQ gives on the real pages. Text here must match what the app does. */

export interface GuideStep {
  title: string
  text: string
  /** Page to open first. Without it, the step stays wherever the person is. */
  path?: string
  /** What to point at, as a CSS selector. The first visible match is used. */
  target?: string
}

export interface Guide {
  id: string
  title: string
  summary: string
  agent?: string
  /** Every permission the steps rely on. */
  needs: string[]
  steps: GuideStep[]
}

const field = (name: string) => `div:has(> [name="${name}"])`
const nav = (to: string) => `nav a[href="${to}"]`
const RUN = '[data-guide="run"]'
const RESULT = '[data-guide="result"]'
const APPROVAL = '[data-guide="approval"]'
const RECORDS = ['agents.run', 'records.import', 'finance.view']
const DECIDE = ['agents.run', 'approvals.decide', 'finance.view']

export const GUIDES: Guide[] = [
  {
    id: 'tour',
    title: 'Show me around',
    summary: 'What each page is for.',
    needs: [],
    steps: [
      { path: '/', target: nav('/'), title: 'Start here each day', text: 'The Overview shows how the business is doing and what needs you, most serious first.' },
      { path: '/agents', target: nav('/agents'), title: 'Meet your nine agents', text: 'Each agent looks after one department. Open one, choose a task and run it. They work from your records, so better records mean better answers.' },
      { path: '/assistant', target: nav('/assistant'), title: 'Not sure who to ask? Ask me', text: 'Type a question in your own words. I choose the right agents and explain what they found.' },
      { path: '/workflows', target: nav('/workflows'), title: 'Put routine work on a schedule', text: 'A workflow runs the same agent tasks at a set time, such as a stock check every Monday.' },
      { path: '/approvals', target: nav('/approvals'), title: 'You have the last word', text: 'Orders and messages that agents prepare wait here. An owner or manager approves them, and nothing goes out until you send it.' },
      { path: '/guide', target: nav('/guide'), title: 'Come back any time', text: 'Every walkthrough is on this page. Pick one and I will show you on the real screens.' },
    ],
  },
  {
    id: 'add-stock',
    title: 'Add a stock item',
    summary: 'Enter one product, and choose when to be warned.',
    agent: 'inventory',
    needs: RECORDS,
    steps: [
      { path: '/agents/inventory?do=add_item', target: field('name'), title: 'Name the item', text: 'Include the size, so similar items are easy to tell apart. For example, “Oat milk 1 L”.' },
      { target: field('sku'), title: 'Give it a code', text: 'Any short code works, as long as no other item uses it. The code on the box is a good choice.' },
      { target: field('on_hand'), title: 'Count what you have', text: 'Enter how many are on the shelf now. After this, record changes with Update stock.' },
      { target: field('unit_cost'), title: 'Cost and selling price', text: 'Enter the price for one, in the same unit you count in. Agents use these for order costs and stock value.' },
      { target: field('reorder_point'), title: 'Choose your warning level', text: 'If you sell 4 a day and delivery takes 5 days, you need 20 to get by. Add a few spare and enter 25.' },
      { target: field('reorder_quantity'), title: 'Your usual order size', text: 'The reorder plan suggests orders in multiples of this, such as a full case.' },
      { target: field('supplier_id'), title: 'Pick a supplier', text: 'You can leave this empty, but an agent can only prepare an order when it knows who to order from. Add suppliers with Import records.' },
      { target: RUN, title: 'Save it', text: 'Press the button. If something needs fixing, the field tells you what. Your item then counts in every stock warning and forecast.' },
    ],
  },
  {
    id: 'update-stock',
    title: 'Record a sale, delivery or count',
    summary: 'Keep stock numbers right as things move.',
    agent: 'inventory',
    needs: RECORDS,
    steps: [
      { path: '/agents/inventory?do=update_stock', target: field('item_id'), title: 'Choose the item', text: 'If it isn’t in the list, add it first with Add a stock item.' },
      { target: field('change'), title: 'Say what happened', text: 'Choose a delivery, a sale, a return or a count. Sales matter most, because forecasts are worked out from them.' },
      { target: field('quantity'), title: 'Enter how many', text: 'For a count, enter the total you found and I work out the difference. Otherwise, enter only how many moved.' },
      { target: RUN, title: 'Save the change', text: 'The result shows the number before and after. If a delivery matches an open order exactly, that order is marked as received.' },
      { path: '/agents/inventory?do=stock_levels', target: RUN, title: 'See the whole shelf', text: 'Run Stock levels to see every item and how many days it will last.' },
    ],
  },
  {
    id: 'import',
    title: 'Bring in a spreadsheet',
    summary: 'Add many suppliers, items, customers or invoices at once.',
    agent: 'administration',
    needs: RECORDS,
    steps: [
      { path: '/agents/administration?do=import_records', target: field('kind'), title: 'Choose what is in the file', text: 'The order matters. Import suppliers before stock, and customers before the invoices you sent them.' },
      { target: 'form a[download]', title: 'Start from the template', text: 'Once you choose a type, a template link appears. It has the right column names. Fill it in with Excel or Google Sheets.' },
      { target: 'input[type="file"]', title: 'Add your file', text: 'Save the sheet as CSV, then choose it here. You can also paste the rows below.' },
      { target: RUN, title: 'Import it', text: 'If any row has a problem, nothing is saved and you get a list of lines to fix. So it is safe to try.' },
    ],
  },
  {
    id: 'reorder',
    title: 'Order what is running low',
    summary: 'From low stock to an approved purchase order.',
    agent: 'inventory',
    needs: DECIDE,
    steps: [
      { path: '/agents/inventory?do=reorder_plan', target: RUN, title: 'Ask for a reorder plan', text: 'Press the button. Inventory asks Administration for delivery times and Finance for supplier balances.' },
      { target: RESULT, title: 'Check the suggestion', text: 'When the result appears, look at the quantities. If they look right, choose Send for approval. If nothing is low, you can stop here.' },
      { path: '/approvals', target: APPROVAL, title: 'Approve the order', text: 'Read the message, change it if you like, and approve. This creates a draft order. Nothing is sent to the supplier.' },
      { target: APPROVAL, title: 'Send it, then say so', text: 'If email is set up, choose Send email. Otherwise, copy the message into your own email and choose Mark as sent. Then the stock counts as on its way.' },
      { path: '/agents/inventory?do=update_stock', target: field('change'), title: 'When it arrives', text: 'Come back here and record the delivery. That puts the items on your shelf.' },
    ],
  },
  {
    id: 'late-payments',
    title: 'Chase late payments',
    summary: 'Write a reminder for each customer who owes you.',
    agent: 'finance',
    needs: DECIDE,
    steps: [
      { path: '/agents/finance?do=overdue_payments', target: RUN, title: 'See who owes you', text: 'Press the button to list overdue invoices and how late each one is.' },
      { path: '/agents/finance?do=draft_reminders', target: RUN, title: 'Draft the reminders', text: 'Finance writes one message for each customer. Choose Send for approval on the ones you want.' },
      { path: '/approvals', target: APPROVAL, title: 'Approve and send', text: 'Check your bank first, in case they have just paid. Then approve. Choose Send email if you see it, or send it yourself and choose Mark as sent.' },
      { path: '/agents/finance?do=record_payment', target: field('invoice_id'), title: 'When they pay', text: 'Come back here, choose the invoice and save. The warning clears once nothing is owed.' },
    ],
  },
  {
    id: 'daily-money',
    title: 'Record money in and out',
    summary: 'Payments, invoices, bills and expenses, one at a time.',
    agent: 'finance',
    needs: RECORDS,
    steps: [
      { path: '/agents/finance?do=record_payment', target: field('invoice_id'), title: 'Someone paid', text: 'Choose the invoice or bill. Leave the amount empty if all of it was paid, or enter part of it.' },
      { path: '/agents/finance?do=add_invoice', target: field('number'), title: 'You sent an invoice', text: 'Enter it here, with the customer. If it isn’t paid on time, you are warned and a reminder can be drafted.' },
      { path: '/agents/finance?do=add_bill', target: field('number'), title: 'A bill arrived', text: 'Enter supplier bills here. You are told if it looks like one you already have.' },
      { path: '/agents/finance?do=add_expense', target: field('description'), title: 'You spent something', text: 'Rent, fuel and other running costs go here. They count in your profit and cash forecast.' },
    ],
  },
  {
    id: 'autopilot',
    title: 'Let me keep watch',
    summary: 'Turn on Autopilot, so problems are looked into without asking.',
    needs: DECIDE,
    steps: [
      { path: '/autopilot', target: '[role="switch"]', title: 'Switch it on', text: 'I check for new warnings every 15 minutes while the server is running. This sends records to the AI provider named on this page, so read that note first.' },
      { target: '#investigations', title: 'Follow what I do', text: 'Each investigation shows which agents I asked, what I decided about each warning, and why.' },
      { path: '/approvals', target: nav('/approvals'), title: 'Decide what happens', text: 'Anything I prepare waits here with my reason. If you reject it, say why. I take that into account next time.' },
    ],
  },
  {
    id: 'workflow',
    title: 'Set up a routine',
    summary: 'Run the same tasks every day, week or month.',
    needs: ['agents.run'],
    steps: [
      { path: '/workflows', target: 'main a[href="/workflows/new"]', title: 'Start with a ready-made one', text: 'If one on this page fits, use that. Otherwise, choose New workflow to build your own.' },
      { path: '/workflows/new', target: '#steps', title: 'Choose the steps', text: 'Add agent tasks in the order they should run. Some can send what they prepare straight to Approvals.' },
      { title: 'Pick a time and save', text: 'Choose the days and the time, then save. It runs while the server is on, and each run is kept so you can see what it found.' },
    ],
  },
]

/** Plain-words introductions, with the task to try first. */
export const AGENT_HELP: { key: string; when: string; task: string; label: string }[] = [
  { key: 'inventory', when: 'What is running out, and what should I order?', task: 'stock_levels', label: 'Check stock levels' },
  { key: 'finance', when: 'Who owes me money, and will I have enough cash?', task: 'overdue_payments', label: 'See overdue payments' },
  { key: 'customer_service', when: 'Which customers are unhappy, and what do I say?', task: 'open_complaints', label: 'See open complaints' },
  { key: 'administration', when: 'How do I add my records, and are they complete?', task: 'missing_details', label: 'Check for missing details' },
  { key: 'sales_marketing', when: 'What is selling, and which leads come first?', task: 'sales_trends', label: 'See sales trends' },
  { key: 'hr', when: 'Who is away, and which requests are waiting?', task: 'leave_requests', label: 'See leave requests' },
  { key: 'compliance', when: 'Which deadlines and documents am I missing?', task: 'calendar', label: 'Open the calendar' },
  { key: 'business_intelligence', when: 'How is the whole business doing?', task: 'attention', label: 'See what needs attention' },
  { key: 'risk', when: 'Is this bill or payment request safe to pay?', task: 'check_request', label: 'Check a payment request' },
]
