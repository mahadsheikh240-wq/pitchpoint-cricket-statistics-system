
const searchForm = document.getElementById("searchForm");
const playerInput = document.getElementById("playerInput");
const searchButton = document.getElementById("searchButton");
const messageArea = document.getElementById("messageArea");
const resultsSection = document.getElementById("resultsSection");
const statsContainer = document.getElementById("statsContainer");

const formatNames = {
    test: "TEST",
    odi: "ODI",
    t20i: "T20I"
};

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[character]);
}

function showMessage(message, type = "") {
    messageArea.innerHTML = `
        <div class="message ${type}">
            ${escapeHTML(message)}
        </div>
    `;
}

function displaySuggestions(matches) {
    messageArea.innerHTML = `
        <div class="message">Did you mean one of these players?</div>
        <div class="suggestion-list">
            ${matches.map(player => `
                <button
                    class="suggestion-button"
                    data-player="${escapeHTML(player.player_name)}"
                    type="button"
                >
                    ${escapeHTML(player.player_name)}
                </button>
            `).join("")}
        </div>
    `;
}

function displayStat(label, value) {
    const displayValue =
        value === null || value === undefined || value === ""
            ? "—"
            : value;

    return `
        <div class="stat-row">
            <span>${escapeHTML(label)}</span>
            <strong>${escapeHTML(displayValue)}</strong>
        </div>
    `;
}

function displayFormatCard(stats) {
    const format = stats.format;
    const title = formatNames[format] || format.toUpperCase();

    return `
        <article class="format-card">
            <div class="format-title">
                <h3>${escapeHTML(title)}</h3>
                <span>FORMAT</span>
            </div>

            <div class="stat-group-title">BATTING</div>

            ${displayStat("Matches", stats.matches)}
            ${displayStat("Innings", stats.innings)}
            ${displayStat("Runs", stats.runs)}
            ${displayStat("Average", stats.average)}
            ${displayStat("Strike Rate", stats.strike_rate)}
            ${displayStat("Highest Score", stats.highest_score)}
            ${displayStat("Centuries", stats.hundreds)}
            ${displayStat("Half-centuries", stats.fifties)}

            <div class="stat-group-title">BOWLING</div>

            ${displayStat("Wickets", stats.wickets)}
            ${displayStat("Bowling Average", stats.bowling_average)}
            ${displayStat("Economy", stats.economy)}
            ${displayStat("Bowling Strike Rate", stats.bowling_strike_rate)}
            ${displayStat("Best Bowling", stats.best_bowling)}
            ${displayStat("Five-wicket Hauls", stats.five_wicket_hauls)}
        </article>
    `;
}

function displayPlayer(data) {
    document.getElementById("playerName").textContent =
        data.player_name;

    document.getElementById("playerId").textContent =
        `Player ID: ${data.player_id}`;

    const statistics = data.statistics || [];

    const order = { test: 1, odi: 2, t20i: 3 };

    statistics.sort((a, b) =>
        (order[a.format] || 99) - (order[b.format] || 99)
    );

    statsContainer.innerHTML = statistics.length
        ? statistics.map(displayFormatCard).join("")
        : `<p class="empty-stat">No statistics available.</p>`;

    resultsSection.hidden = false;
    messageArea.innerHTML = "";

    resultsSection.scrollIntoView({
        behavior: "smooth",
        block: "start"
    });
}

async function searchPlayer(playerName) {
    const query = playerName.trim();

    if (!query) {
        showMessage("Please enter a player's name.", "error");
        return;
    }

    resultsSection.hidden = true;
    messageArea.innerHTML = "";

    searchButton.disabled = true;
    searchButton.textContent = "Searching...";

    try {
        const response = await fetch(
            `/api/player?q=${encodeURIComponent(query)}`
        );

        const data = await response.json();

        if (data.matches) {
            displaySuggestions(data.matches);
            return;
        }

        if (!response.ok) {
            showMessage(data.error || "Player not found.", "error");
            return;
        }

        displayPlayer(data);

    } catch (error) {
        showMessage(
            "Unable to connect to the server. Please try again.",
            "error"
        );
        console.error("Search error:", error);

    } finally {
        searchButton.disabled = false;
        searchButton.innerHTML = 'Search <span>→</span>';
    }
}

searchForm.addEventListener("submit", function (event) {
    event.preventDefault();
    searchPlayer(playerInput.value);
});

messageArea.addEventListener("click", function (event) {
    const button = event.target.closest(".suggestion-button");

    if (button) {
        const playerName = button.dataset.player;
        playerInput.value = playerName;
        searchPlayer(playerName);
    }
});
