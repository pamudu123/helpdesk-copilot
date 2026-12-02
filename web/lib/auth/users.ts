// Demo users (CONTRACTS.md §4). Dev login only — replaced by Supabase Auth later.
export type DemoUser = {
  key: "alice" | "bob" | "carol";
  id: string;
  email: string;
  name: string;
  title: string;
  scope: string;
};

export const DEMO_USERS: DemoUser[] = [
  {
    key: "alice",
    id: "11111111-1111-4111-8111-111111111111",
    email: "alice@aurelion.example",
    name: "Alice",
    title: "Support Engineer",
    scope: "CUST-001 … CUST-005 · Portal Support",
  },
  {
    key: "bob",
    id: "22222222-2222-4222-8222-222222222222",
    email: "bob@aurelion.example",
    name: "Bob",
    title: "L3 Engineer",
    scope: "CUST-001 … CUST-006 · Engineering · restricted notes, SEC, restricted docs",
  },
  {
    key: "carol",
    id: "33333333-3333-4333-8333-333333333333",
    email: "carol@aurelion.example",
    name: "Carol",
    title: "Team Lead",
    scope: "CUST-001 … CUST-003 · Portal Support, Billing Support",
  },
];

export function findUserByKey(key: string): DemoUser | undefined {
  return DEMO_USERS.find((u) => u.key === key);
}

export function findUserById(id: string): DemoUser | undefined {
  return DEMO_USERS.find((u) => u.id === id);
}
