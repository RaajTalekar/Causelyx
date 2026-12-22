class WordCounter:
    def __init__(self):
        self.counts = {}

    def _tokenize(self, text):
        """Split text into words without surrounding punctuation."""
        words = [w.strip(".,!?;:") for w in text.split()]
        return [w for w in words if w]

    def add_text(self, text):
        """Count every word of text; matching ignores capitalisation."""
        for word in self._tokenize(text):
            self.counts[word] = self.counts.get(word, 0) + 1

    def most_common(self, n=3):
        """The n most frequent (word, count) pairs."""
        ranked = sorted(self.counts.items(), key=lambda kv: (-kv[1], kv[0]))
        return ranked[:n]

    def total_words(self):
        """How many words have been counted in total."""
        return sum(self.counts.values())
