export class PeakTracker {
    constructor() {
        this.peakHistory = new Map();
        this.peakDots = [];
        this.maxPeakAge = 300000;
    }

    clearPeaks() {
        this.peakHistory.clear();
        this.peakDots = [];
    }

    updatePeaks(currentPeaks) {
        const currentFrame = performance.now();

        currentPeaks.forEach(peak => {
            const freqKey = Math.round(peak.freq);
            if (this.peakHistory.has(freqKey)) {
                const existing = this.peakHistory.get(freqKey);
                existing.count++;
                existing.lastSeen = currentFrame;
            } else {
                this.peakHistory.set(freqKey, {
                    count: 1,
                    lastSeen: currentFrame,
                    x: peak.x,
                    freq: peak.freq
                });
                this.peakDots.push({
                    freq: peak.freq,
                    x: peak.x,
                    count: 1,
                    age: 0
                });
            }
        });

        // Update peak dots
        this.peakDots = this.peakDots.filter(dot => {
            const peakData = this.peakHistory.get(Math.round(dot.freq));
            if (peakData) {
                dot.count = peakData.count;
                dot.age++;
                return dot.age < this.maxPeakAge;
            }
            return false;
        });
    }

    drawPeakDots(ctx, margin) {
        this.peakDots.forEach(dot => {
            const count = dot.count;
            const age = dot.age;

            // Color based on count: green -> yellow -> red
            let color;
            if (count <= 5) {
                color = '#00ff00';
            } else if (count <= 30) {
                const t = (count - 5) / 10;
                const r = Math.floor(255 * t);
                const g = 255;
                color = `rgb(${r}, ${g}, 0)`;
            } else if (count <= 60) {
                const t = (count - 15) / 15;
                const g = Math.floor(255 * (1 - t));
                color = `rgb(255, ${g}, 0)`;
            } else {
                color = '#ff0000';
            }

            // Fade based on age
            const alpha = Math.max(0.3, 1 - (age / this.maxPeakAge));

            // Draw stacked dots
            const dotsToShow = Math.min(count, 10);
            for (let i = 0; i < dotsToShow; i++) {
                ctx.fillStyle = color.replace('rgb', 'rgba').replace(')', `, 0.7)`);
                ctx.beginPath();
                ctx.arc(dot.x, margin - 10 - i * 4, 3, 0, Math.PI * 2);
                ctx.fill();
            }
        });
    }

    getTopPeaks(limit = 10) {
        return Array.from(this.peakHistory.entries())
            .map(([freq, data]) => ({freq, ...data}))
            .sort((a, b) => b.count - a.count)
            .slice(0, limit);
    }
}