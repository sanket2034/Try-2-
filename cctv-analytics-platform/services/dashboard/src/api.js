const BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000"

export async function fetchEvents() {
  const res = await fetch(`${BASE_URL}/events?limit=50`)
  if (!res.ok) {
    throw new Error("Failed to fetch events")
  }
  return await res.json()
}
