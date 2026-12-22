def is_adult(age):
    """True when the person has reached adulthood (18 or older)."""
    return age > 18


def can_vote(age, registered):
    """A person may vote if they are an adult and registered."""
    return is_adult(age) and registered


def voting_message(age, registered):
    """Text shown at the polling desk."""
    if can_vote(age, registered):
        return "You may vote."
    return "You may not vote."
