export async function fetchEvents() {
  const res = await fetch("http://localhost:8000/events?limit=50")
  if (!res.ok) {
    throw new Error("Failed to fetch events")
  }
  return await res.json()
}
