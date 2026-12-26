export class DrawingUtils {
    static drawGrid(ctx, width, height) {
        const margin = 60;
        ctx.strokeStyle = '#1a1a1a';
        ctx.lineWidth = 1;

        // --- 1. REMOVED VERTICAL LINES FROM HERE ---
        // (They are now drawn in drawFrequencyLabels to ensure alignment)

        // --- 2. REMOVED HORIZONTAL LINES FROM HERE ---
        // (They are now drawn in drawAmplitudeLabels to ensure alignment)

        // --- 3. Draw Border Box Only ---
        ctx.strokeStyle = '#333';
        ctx.lineWidth = 2;
        ctx.strokeRect(margin, margin, width - margin * 2, height - margin * 2);
    }

    static drawFrequencyLabels(ctx, width, height, minFreq, maxFreq) {
        const margin = 60;
        
        // Your Custom Frequency List
        // These will be the exact locations of the vertical grid lines
        const frequencies = [
            5, 10, 20, 30, 40, 50, 
            100, 200, 300, 400, 500, 
            1000, 2000, 3000, 4000, 5000, 
            10000, 17000, 20000, 24000
        ];

        ctx.font = '11px Space Mono';
        ctx.textAlign = 'center';

        // Calculate Log Range for the current view
        const logMin = Math.log(minFreq);
        const logMax = Math.log(maxFreq);
        const logRange = logMax - logMin;
        const plotWidth = width - margin * 2;

        frequencies.forEach(freq => {
            // Only draw if within current Viewport
            if (freq >= minFreq && freq <= maxFreq) {
                
                // 1. Calculate Exact X Position
                // We use the same math as the SpectrumVisualizer to ensure perfect sync
                const logFreq = Math.log(freq);
                const t = (logFreq - logMin) / logRange;
                const x = margin + t * plotWidth;

                // 2. Draw Vertical Grid Line
                ctx.strokeStyle = '#222'; // Dark grey for grid
                ctx.lineWidth = 1;
                // specialized color for standard markers
                if (freq === 1000 || freq === 100 || freq === 10000) {
                     ctx.strokeStyle = '#333'; // Slightly brighter for 100/1k/10k
                }
                
                ctx.beginPath();
                ctx.moveTo(x, margin);
                ctx.lineTo(x, height - margin);
                ctx.stroke();

                // 3. Draw Label
                ctx.fillStyle = '#888';
                
                // Formatting logic
                let label;
                if (freq >= 1000) {
                    label = `${freq / 1000}k`;
                } else {
                    label = freq.toString();
                }
                
                // Prevent labels from overlapping the border too much
                if (x > margin + 10 && x < width - margin - 10) {
                    ctx.fillText(label, x, height - margin + 20);
                }
            }
        });

        // Main Axis Title
        ctx.fillStyle = '#666';
        ctx.fillText('Frequency (Hz)', width / 2, height - 15);
    }

    static drawAmplitudeLabels(ctx, width, height, minDb = -100, maxDb = 0) {
        const margin = 60;
        const plotHeight = height - margin * 2;
        
        ctx.fillStyle = '#888';
        ctx.font = '11px Space Mono';
        ctx.textAlign = 'right';
        
        // Define specific dB steps we want lines for
        // (Instead of random calculated decimals)
        const dbSteps = [0, -6, -12, -18, -24, -30, -35, -40, -50, -60, -80, -100];
        
        dbSteps.forEach(db => {
            if (db >= minDb && db <= maxDb) {
                // Map dB to Y pixel
                const range = maxDb - minDb;
                const t = (db - minDb) / range;
                const y = margin + plotHeight - (t * plotHeight);
                
                // 1. Draw Horizontal Grid Line
                ctx.strokeStyle = (db === 0) ? '#555' : '#222'; // Brighter line for 0dB
                ctx.lineWidth = 1;
                
                ctx.beginPath();
                ctx.moveTo(margin, y);
                ctx.lineTo(width - margin, y);
                ctx.stroke();

                // 2. Draw Label
                // Only draw if it's not too close to the edges
                if (y > margin + 5 && y < height - margin - 5) {
                    ctx.fillText(`${db}`, margin - 10, y + 4);
                }
            }
        });

        // Axis Title
        ctx.save();
        ctx.translate(20, height / 2);
        ctx.rotate(-Math.PI / 2);
        ctx.textAlign = 'center';
        ctx.fillText('Amplitude (dB)', 0, 0);
        ctx.restore();
    }
}