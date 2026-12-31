/** Short business lessons: one a day on the Overview, all of them on the welcome page. */
export const LESSONS = [
  { title: 'Profit is not cash.', text: 'You can sell well and still be unable to pay rent if customers pay late. Watch both.' },
  { title: 'Order before you run low.', text: 'Multiply what you sell in a day by the days a delivery takes. That is the least you need on the shelf when you order.' },
  { title: 'Ask early for late payments.', text: 'A friendly reminder in the first week is an easier conversation than a firm one in the second month.' },
  { title: 'Know your biggest customer.', text: 'If one customer brings in a third of your sales, keeping them, and finding others, belongs on your list.' },
  { title: 'Count the shelf.', text: 'Records drift through breakage and mistakes. Counting a few items each week keeps every forecast honest.' },
  { title: 'Small monthly costs are yearly costs.', text: 'Multiply each subscription by twelve before you decide whether it is worth keeping.' },
  { title: 'A quick reply buys time.', text: 'You don’t need the full answer to write back. Say what you are checking and when they will hear from you.' },
]

/** The same lesson all day, then the next one. */
export function lessonFor(day: string) {
  return LESSONS[Math.floor(Date.parse(day) / 86_400_000) % LESSONS.length]!
}
