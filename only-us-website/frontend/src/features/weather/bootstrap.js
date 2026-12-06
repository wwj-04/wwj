// The backend already protects the upstream weather service with a short cache.
// Removing the old browser cache here prevents a reopened page showing weather
// from a previous visit for another half hour.
try {
  for (let index = localStorage.length - 1; index >= 0; index -= 1) {
    const key = localStorage.key(index);
    if (key?.startsWith("loveWeather30:")) localStorage.removeItem(key);
  }
} catch {
  // Private browsing modes can make localStorage unavailable.
}
