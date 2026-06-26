"""Readiness scoring: 6 dimensions x 4 questions, each 0-4 -> 0-100 composite."""
import config


def score_assessment(responses):
    """
    responses: {dimension: [int,int,int,int]} with values in 0..MAX_SCORE_PER_QUESTION.
    Returns (composite_0_100, {dimension: dim_score_0_100}).
    """
    q_per = config.QUESTIONS_PER_DIMENSION
    max_q = config.MAX_SCORE_PER_QUESTION
    dim_scores = {}
    for dim in config.READINESS_DIMENSIONS:
        ans = responses.get(dim, [])
        if len(ans) != q_per:
            raise ValueError(f"Dimension '{dim}' needs {q_per} answers, got {len(ans)}")
        for a in ans:
            if not (0 <= a <= max_q):
                raise ValueError(f"Answer {a} out of range 0..{max_q}")
        dim_scores[dim] = round(100.0 * sum(ans) / (q_per * max_q), 1)
    composite = round(sum(dim_scores.values()) / len(dim_scores), 1)
    return composite, dim_scores
